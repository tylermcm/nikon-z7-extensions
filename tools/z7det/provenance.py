"""Photo-level partitions and overlap checks, independent of augmentation seeds."""
import hashlib
import json
from pathlib import Path


def source_id(path, root):
    """Stable dataset-relative identity across machines (not a content hash)."""
    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


def partition_paths(paths, root, partition):
    if partition not in ('selection', 'test'):
        raise ValueError('expected selection or test partition')
    bucket = 0 if partition == 'selection' else 1
    return [p for p in paths if hashlib.sha256(source_id(p, root).encode()).digest()[0] % 2 == bucket]


def check_disjoint(selection, test):
    """Fail closed when independent source sets cannot be established."""
    sets = []
    for directory in (selection, test):
        path = Path(directory) / 'sources.json'
        if not path.is_file():
            raise ValueError(f'{path} missing; regenerate with gen.py --partition selection/test')
        data = json.loads(path.read_text())
        sources = data.get('sources')
        if data.get('version') != 1 or not isinstance(sources, list) or not sources:
            raise ValueError(f'{path}: unsupported or empty source manifest')
        if not all(isinstance(s, str) and s for s in sources):
            raise ValueError(f'{path}: invalid source identities')
        sets.append(set(sources))
    overlap = sets[0] & sets[1]
    if overlap:
        raise ValueError(f'selection/test share {len(overlap)} source photos (including backgrounds)')


def fold_paths(paths, root, fold, folds):
    """Stable multiway split for checkpoint validation, selection and test."""
    if folds < 2 or not 0 <= fold < folds:
        raise ValueError('fold must be in [0, folds), with at least two folds')
    return [p for p in paths if int.from_bytes(hashlib.sha256(source_id(p, root).encode()).digest()[:8], 'big') % folds == fold]
