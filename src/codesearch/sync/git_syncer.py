"""RepoSyncer — clone (shallow), pull, diff detection, file filtering, language detection.

Handles:
- Shallow clone for first run, incremental fetch for subsequent runs.
- git diff --name-status for changeset detection.
- File filtering: binary blocklist, size limit, exclude patterns, minified detection.
- Language detection from file extension.
- Renames decomposed to delete + add.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
from fnmatch import fnmatch
from pathlib import Path

from codesearch.models import (
    Changeset,
    FileChange,
    RepoConfig,
    SyncConfig,
)

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Extension → language mapping
# ---------------------------------------------------------------------------

LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".jsx": "jsx",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".c": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".h": "c",
    ".hpp": "cpp",
    ".cs": "c_sharp",
    ".swift": "swift",
    ".kt": "kotlin",
    ".scala": "scala",
    ".php": "php",
    ".lua": "lua",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "bash",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".md": "markdown",
    ".html": "html",
    ".css": "css",
    ".sql": "sql",
    ".toml": "toml",
    ".tf": "hcl",
    ".r": "r",
    ".R": "r",
    ".pl": "perl",
    ".pm": "perl",
}

# Binary extensions to skip
BINARY_EXTENSIONS: set[str] = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".svg", ".webp",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".exe", ".dll", ".so", ".dylib", ".o", ".a",
    ".zip", ".gz", ".tar", ".bz2", ".xz", ".7z", ".rar",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".pyc", ".pyo", ".class", ".jar",
    ".db", ".sqlite", ".sqlite3",
    ".bin", ".dat", ".pak",
    ".mp3", ".mp4", ".avi", ".mkv", ".wav", ".flac",
    ".min.js", ".min.css",
}


class RepoSyncer:
    """Clone, pull, and detect file changes for a repository."""

    def __init__(self, config: SyncConfig | dict | None = None):
        if isinstance(config, SyncConfig):
            self.repos_dir = config.repos_dir
            self.max_file_size = config.max_file_size_bytes
            self.exclude_patterns = config.exclude_patterns
        elif isinstance(config, dict):
            self.repos_dir = config.get("repos_dir", "./data/repos")
            self.max_file_size = config.get("max_file_size_bytes", 1_000_000)
            self.exclude_patterns = config.get("exclude_patterns", [
                "node_modules/", "vendor/", "__pycache__/", "dist/", ".git/",
            ])
        else:
            self.repos_dir = "./data/repos"
            self.max_file_size = 1_000_000
            self.exclude_patterns = [
                "node_modules/", "vendor/", "__pycache__/", "dist/", ".git/",
            ]

        # Tracks last indexed SHA per repo (in-memory; persistent via local_db)
        self._last_sha: dict[str, str] = {}

    def sync(self, repo: RepoConfig, incremental: bool = True) -> Changeset:
        """Sync a repo and return the changeset of modified files."""
        repo_dir = Path(self.repos_dir) / repo.repo_id

        if not repo_dir.exists():
            return self._full_clone(repo, repo_dir)

        if not incremental:
            # Full re-index: delete and re-clone
            import shutil
            shutil.rmtree(repo_dir)
            return self._full_clone(repo, repo_dir)

        return self._incremental_pull(repo, repo_dir)

    def update_last_indexed_sha(self, repo: RepoConfig, sha: str) -> None:
        self._last_sha[repo.repo_id] = sha

    def get_last_indexed_sha(self, repo_id: str) -> str | None:
        return self._last_sha.get(repo_id)

    # ------------------------------------------------------------------
    # Clone
    # ------------------------------------------------------------------

    def _full_clone(self, repo: RepoConfig, repo_dir: Path) -> Changeset:
        repo_dir.parent.mkdir(parents=True, exist_ok=True)
        log.info("Cloning %s (branch=%s) → %s", repo.url, repo.branch, repo_dir)

        self._run_git([
            "clone", "--depth", "1", "--single-branch",
            "--branch", repo.branch, repo.url, str(repo_dir),
        ])

        commit_sha = self._get_head_sha(repo_dir)
        files = self._scan_all_files(repo, repo_dir, commit_sha)

        return Changeset(
            repo_id=repo.repo_id,
            commit_sha=commit_sha,
            previous_sha=None,
            files=files,
            sync_mode="full",
        )

    # ------------------------------------------------------------------
    # Incremental pull
    # ------------------------------------------------------------------

    def _incremental_pull(self, repo: RepoConfig, repo_dir: Path) -> Changeset:
        previous_sha = self._last_sha.get(repo.repo_id) or self._get_head_sha(repo_dir)

        log.info("Fetching %s (branch=%s)", repo.repo_id, repo.branch)
        self._run_git(["fetch", "origin", repo.branch], cwd=repo_dir)

        new_sha = self._run_git(
            ["rev-parse", f"origin/{repo.branch}"], cwd=repo_dir
        ).strip()

        if new_sha == previous_sha:
            log.info("No changes for %s", repo.repo_id)
            return Changeset(
                repo_id=repo.repo_id,
                commit_sha=new_sha,
                previous_sha=previous_sha,
                files=[],
                sync_mode="incremental",
            )

        # Check for force push via merge-base
        merge_base = self._run_git(
            ["merge-base", previous_sha, new_sha], cwd=repo_dir, check=False
        ).strip()

        if not merge_base:
            log.warning("No merge-base for %s — falling back to full re-index", repo.repo_id)
            import shutil
            shutil.rmtree(repo_dir)
            return self._full_clone(repo, repo_dir)

        # Get diff
        diff_output = self._run_git(
            ["diff", "--name-status", previous_sha, f"origin/{repo.branch}", "--"],
            cwd=repo_dir,
        )

        # Update working tree AND HEAD to the new SHA
        self._run_git(["reset", "--hard", f"origin/{repo.branch}"], cwd=repo_dir)

        files = self._parse_diff(repo, repo_dir, diff_output, new_sha)

        return Changeset(
            repo_id=repo.repo_id,
            commit_sha=new_sha,
            previous_sha=previous_sha,
            files=files,
            sync_mode="incremental",
        )

    # ------------------------------------------------------------------
    # File scanning
    # ------------------------------------------------------------------

    def _scan_all_files(self, repo: RepoConfig, repo_dir: Path, commit_sha: str) -> list[FileChange]:
        """Scan all files in a freshly cloned repo."""
        files: list[FileChange] = []
        for path in repo_dir.rglob("*"):
            if not path.is_file():
                continue
            rel = str(path.relative_to(repo_dir))
            if self._should_skip(rel, path):
                continue
            language = detect_language(rel)
            if not language:
                continue
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if self._is_minified(content, path):
                continue
            files.append(FileChange(
                repo_id=repo.repo_id,
                file_path=rel,
                language=language,
                content=content,
                change_type="added",
                commit_sha=commit_sha,
            ))
        return files

    def _parse_diff(
        self, repo: RepoConfig, repo_dir: Path, diff_output: str, commit_sha: str
    ) -> list[FileChange]:
        """Parse git diff --name-status output into FileChange list."""
        files: list[FileChange] = []
        for line in diff_output.strip().split("\n"):
            if not line.strip():
                continue
            parts = line.split("\t")
            status = parts[0][0]  # First char: A, M, D, R

            match status:
                case "D":
                    file_path = parts[1]
                    language = detect_language(file_path)
                    files.append(FileChange(
                        repo_id=repo.repo_id,
                        file_path=file_path,
                        language=language or "unknown",
                        content=None,
                        change_type="deleted",
                        commit_sha=commit_sha,
                    ))

                case "R":
                    # Rename → decompose to delete + add
                    old_path = parts[1]
                    new_path = parts[2]

                    # Delete old
                    files.append(FileChange(
                        repo_id=repo.repo_id,
                        file_path=old_path,
                        language=detect_language(old_path) or "unknown",
                        content=None,
                        change_type="deleted",
                        commit_sha=commit_sha,
                    ))

                    # Add new
                    full_path = repo_dir / new_path
                    if self._should_skip(new_path, full_path):
                        continue
                    language = detect_language(new_path)
                    if not language:
                        continue
                    try:
                        content = full_path.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    if self._is_minified(content, full_path):
                        continue
                    files.append(FileChange(
                        repo_id=repo.repo_id,
                        file_path=new_path,
                        language=language,
                        content=content,
                        change_type="added",
                        commit_sha=commit_sha,
                        old_file_path=old_path,
                    ))

                case "A" | "M":
                    file_path = parts[1]
                    full_path = repo_dir / file_path
                    if self._should_skip(file_path, full_path):
                        continue
                    language = detect_language(file_path)
                    if not language:
                        continue
                    try:
                        content = full_path.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    if self._is_minified(content, full_path):
                        continue
                    change_type = "added" if status == "A" else "modified"
                    files.append(FileChange(
                        repo_id=repo.repo_id,
                        file_path=file_path,
                        language=language,
                        content=content,
                        change_type=change_type,
                        commit_sha=commit_sha,
                    ))

        return files

    # ------------------------------------------------------------------
    # Filters
    # ------------------------------------------------------------------

    def _should_skip(self, rel_path: str, full_path: Path) -> bool:
        """Check if a file should be skipped based on filters."""
        # Exclude patterns
        for pattern in self.exclude_patterns:
            if pattern in rel_path or fnmatch(rel_path, f"*{pattern}*"):
                return True

        # Binary extension
        ext = Path(rel_path).suffix.lower()
        if ext in BINARY_EXTENSIONS:
            return True

        # Check for combined minified extensions
        if rel_path.endswith(".min.js") or rel_path.endswith(".min.css"):
            return True

        # File size
        try:
            if full_path.stat().st_size > self.max_file_size:
                return True
        except OSError:
            return True

        # Binary content detection (null bytes in first 8KB)
        try:
            with open(full_path, "rb") as f:
                head = f.read(8192)
                if b"\x00" in head:
                    return True
        except OSError:
            return True

        return False

    @staticmethod
    def _is_minified(content: str, path: Path) -> bool:
        """Heuristic: average line length > 500 chars and > 5KB file size."""
        try:
            size = path.stat().st_size
        except OSError:
            return False
        if size <= 5000:
            return False
        lines = content.split("\n")
        if not lines:
            return False
        avg_len = sum(len(line) for line in lines) / len(lines)
        return avg_len > 500

    # ------------------------------------------------------------------
    # Git helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _run_git(args: list[str], cwd: Path | None = None, check: bool = True) -> str:
        result = subprocess.run(
            ["git"] + args,
            capture_output=True,
            text=True,
            cwd=cwd,
        )
        if check and result.returncode != 0:
            log.error("git %s failed: %s", " ".join(args), result.stderr)
            raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr}")
        return result.stdout

    @staticmethod
    def _get_head_sha(repo_dir: Path) -> str:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, cwd=repo_dir,
        )
        return result.stdout.strip()


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------

def detect_language(file_path: str) -> str | None:
    """Detect language from file extension using LANGUAGE_MAP."""
    ext = Path(file_path).suffix.lower()
    return LANGUAGE_MAP.get(ext)
