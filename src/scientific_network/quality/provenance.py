"""Record deterministic local code, configuration and runtime provenance."""
import ast
import hashlib
import importlib.metadata
import importlib.util
from pathlib import Path
import platform
import sys


def sha256_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def execution_receipt(*entry_modules, configs=()):
    source = Path("src")
    namespace = "scientific_network"
    pending, seen, code = list(entry_modules), set(), {}
    while pending:
        module = pending.pop()
        if module in seen or not (module == namespace or module.startswith(namespace + ".")):
            continue
        seen.add(module)
        location = source.joinpath(*module.split("."))
        module_file = location.with_suffix(".py")
        path = module_file if module_file.is_file() else location / "__init__.py"
        if not path.is_file():
            continue
        code[str(path)] = sha256_file(path)
        parent = module.rpartition(".")[0]
        if parent:
            pending.append(parent)
        package = module if path.name == "__init__.py" else parent
        for statement in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(statement, ast.Import):
                pending.extend(name.name for name in statement.names)
            if isinstance(statement, ast.ImportFrom):
                target = ("." * statement.level) + (statement.module or "")
                if statement.level:
                    target = importlib.util.resolve_name(target, package)
                pending.append(target)
                pending.extend(f"{target}.{name.name}" for name in statement.names)
    return {"source_modules_sha256": dict(sorted(code.items())),
            "configs_sha256": {str(path): sha256_file(path) for path in sorted(set(configs))},
            "dependency_lock_sha256": sha256_file(Path("uv.lock")),
            "python": {"implementation": sys.implementation.name, "version": platform.python_version()},
            "execution_environment": {"platform": sys.platform, "machine": platform.machine(),
                                      "byteorder": sys.byteorder},
            "installed_distributions": dict(sorted((d.metadata["Name"].lower(), d.version)
                                                   for d in importlib.metadata.distributions()))}
