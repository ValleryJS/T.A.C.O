"""Load the telemetry schema (.desc or .proto file) from the schema/ folder.

We do NOT use generated *_pb2.py code. Instead we load the schema at start-up, so a new
game patch only needs a new schema file - no code changes.
"""
import glob
import os
import subprocess
import sys
import tempfile

from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

SERVICE = "sc.game.telemetry.v1.GameTelemetryService"

# HARD RULE: SC Betty is read-only. This is the ONLY method it is allowed to call.
# Anything else (TriggerGameAction, ...) is refused here, before a connection exists.
ALLOWED_METHODS = ("TelemetryStream",)


class Schema:
    """Everything we need from the schema: the request/response classes and the method path."""

    def __init__(self, fds, source):
        self.source = source
        self.pool = descriptor_pool.DescriptorPool()
        _add_in_dependency_order(self.pool, list(fds.file))
        service = self.pool.FindServiceByName(SERVICE)
        method = service.methods_by_name["TelemetryStream"]
        assert method.name in ALLOWED_METHODS
        self.method_path = f"/{SERVICE}/{method.name}"   # what gRPC calls on the wire
        self.Request = message_factory.GetMessageClass(method.input_type)
        self.Response = message_factory.GetMessageClass(method.output_type)
        self.response_descriptor = method.output_type

    def has_path(self, dotted):
        """True if e.g. 'vehicle.state.flight.instruments.speed' exists in the schema."""
        desc = self.response_descriptor
        parts = dotted.split(".")
        for i, part in enumerate(parts):
            field = desc.fields_by_name.get(part)
            if field is None:
                return False
            if i < len(parts) - 1:
                if field.message_type is None:
                    return False
                desc = field.message_type
        return True

    def all_paths(self):
        """List every leaf field path in a stream frame, with its type - handy for field_map.toml."""
        out = []

        def walk(desc, prefix, depth):
            for f in desc.fields:
                path = f"{prefix}.{f.name}" if prefix else f.name
                rep = "[]" if _is_repeated(f) else ""
                if f.message_type is not None and depth < 8:
                    walk(f.message_type, path + rep, depth + 1)
                elif f.enum_type is not None:
                    out.append((path + rep, "enum " + "/".join(v.name for v in f.enum_type.values)))
                else:
                    out.append((path + rep, _TYPE_NAMES.get(f.type, str(f.type))))
        walk(self.response_descriptor, "", 0)
        return out


def _is_repeated(field):
    try:
        return field.is_repeated          # protobuf 6+
    except AttributeError:
        return field.label == field.LABEL_REPEATED


_TYPE_NAMES = {1: "double", 2: "float", 3: "int64", 4: "uint64", 5: "int32", 8: "bool",
               9: "string", 13: "uint32", 18: "sint64", 17: "sint32"}


def _add_in_dependency_order(pool, files):
    """A .proto that imports another must be added after it."""
    added = set()
    while files:
        progress = False
        for f in list(files):
            if all(dep in added for dep in f.dependency):
                pool.Add(f)
                added.add(f.name)
                files.remove(f)
                progress = True
        if not progress:
            missing = {d for f in files for d in f.dependency if d not in added}
            raise RuntimeError(f"schema is missing imported files: {sorted(missing)}")


def find_schema_file(schema_dir, setting):
    """settings.toml [schema] file = "auto" picks the newest .desc/.proto set in schema/."""
    if setting and setting != "auto":
        return setting if os.path.isabs(setting) else os.path.join(os.path.dirname(schema_dir), setting)
    descs = glob.glob(os.path.join(schema_dir, "*.desc"))
    if descs:
        return max(descs, key=os.path.getmtime)
    if glob.glob(os.path.join(schema_dir, "**", "*.proto"), recursive=True):
        return schema_dir           # a folder of .proto files
    raise FileNotFoundError(
        f"No schema in {schema_dir}. Run 'Extract Schema.bat' (game closed), "
        "or drop a .desc file (or .proto files) into that folder.")


def load_schema(path):
    """Load a .desc file, or compile a folder / single file of .proto files."""
    if os.path.isfile(path) and path.endswith(".desc"):
        with open(path, "rb") as f:
            return Schema(descriptor_pb2.FileDescriptorSet.FromString(f.read()), path)
    return Schema(_compile_protos(path), path)


def _compile_protos(path):
    """Turn .proto files into a descriptor set using grpcio-tools (installed with SC Betty).

    The .proto files must sit in folders that match their import names, e.g.
    schema/sc/game/telemetry/v1/types.proto (sc_make_proto produces this layout).
    """
    root = path if os.path.isdir(path) else os.path.dirname(path)
    protos = glob.glob(os.path.join(root, "**", "*.proto"), recursive=True)
    if not protos:
        raise FileNotFoundError(f"no .proto files under {root}")
    out = os.path.join(tempfile.gettempdir(), "sc_betty_schema.desc")
    cmd = [sys.executable, "-m", "grpc_tools.protoc", f"-I{root}", f"--descriptor_set_out={out}",
           "--include_imports"] + [os.path.relpath(p, root) for p in protos]
    subprocess.run(cmd, check=True, cwd=root)
    with open(out, "rb") as f:
        return descriptor_pb2.FileDescriptorSet.FromString(f.read())
