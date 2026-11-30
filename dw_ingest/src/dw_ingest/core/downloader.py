"""下载文件落盘：目录监控 + 归档。

美团文梳的导出有两种落盘方式：
- 浏览器下载事件（save_as 直接拿到）
- 后台直接把文件写进下载目录（虚拟盘 M:\\下载 或真实目录）

所以下载完成后不能只看事件，还要盯目录。归档到 var/raw 保留原始 CSV，
ODS 入库读归档副本，避免依赖虚拟盘。
"""

import hashlib
import os
import time
from pathlib import Path

DATA_EXTS = (".csv", ".xls", ".xlsx", ".txt")


def snapshot(dirs: list[Path]) -> dict[tuple[str, str], tuple[float, int]]:
    """目录快照：(目录, 文件名) -> (mtime, size)。"""
    snap: dict[tuple[str, str], tuple[float, int]] = {}
    for d in dirs:
        try:
            for p in Path(d).iterdir():
                try:
                    if p.is_file():
                        snap[(str(d), p.name)] = (p.stat().st_mtime, p.stat().st_size)
                except OSError:
                    pass
        except Exception:
            continue
    return snap


def wait_new_file(
    dirs: list[Path],
    baseline: dict,
    timeout_s: int = 180,
    quiet_s: int = 3,
    logger=None,
) -> Path:
    """等一个新出现的、且大小连续 quiet_s 秒不再增长的数据文件。"""
    if logger:
        logger.info("等待文件落盘（监控 %s，最长 %s 秒）", " + ".join(str(d) for d in dirs), timeout_s)
    deadline = time.time() + timeout_s
    last_size, last_change, last_key = -1, time.time(), None
    while time.time() < deadline:
        new = {
            k: v
            for k, v in snapshot(dirs).items()
            if k[1].lower().endswith(DATA_EXTS) and (k not in baseline or v != baseline[k])
        }
        if new:
            key, (_, size) = max(new.items(), key=lambda kv: kv[1][0])
            if size > 0 and size == last_size and key == last_key:
                if time.time() - last_change >= quiet_s:
                    fp = Path(key[0]) / key[1]
                    if logger:
                        logger.info("检测到新文件：%s（%s bytes，位于 %s）", key[1], size, key[0])
                    return fp
            else:
                last_size, last_change, last_key = size, time.time(), key
        else:
            last_size, last_change, last_key = -1, time.time(), None
        time.sleep(1.0)
    raise TimeoutError(f"等待 {timeout_s} 秒后监控目录里没有出现新文件：{dirs}")


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(chunk), b""):
            h.update(blk)
    return h.hexdigest()


def unique_path(dest_dir: Path, name: str) -> Path:
    dest = dest_dir / name
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    for i in range(1, 1000):
        cand = dest_dir / f"{stem}_{i}{suffix}"
        if not cand.exists():
            return cand
    raise RuntimeError(f"归档目录里同名文件过多：{name}")


def archive(src: Path, archive_dir: Path, logger=None) -> Path:
    """把下载文件复制到归档目录并校验哈希；源文件一律保留。

    用逐字节读写而不是 shutil.copy2：文梳虚拟盘会拦截 CopyFileW。
    """
    src = Path(src)
    if not src.exists():
        raise FileNotFoundError(f"源文件不存在：{src}")
    archive_dir.mkdir(parents=True, exist_ok=True)
    try:
        if src.resolve().parent == archive_dir.resolve():
            if logger:
                logger.info("文件已在归档目录，跳过复制：%s", src.name)
            return src
    except Exception:
        pass

    dest = unique_path(archive_dir, src.name)
    data = src.read_bytes()
    if not data:
        raise RuntimeError(f"源文件内容为空（可能还没写完）：{src}")
    with open(dest, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if sha256(dest) != hashlib.sha256(data).hexdigest():
        raise RuntimeError(f"归档后哈希不一致：{dest}")
    if logger:
        logger.info("已归档：%s（%s bytes，校验通过）", dest, len(data))
    return dest
