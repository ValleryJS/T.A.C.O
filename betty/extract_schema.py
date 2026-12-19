"""Schema extractor: pull the telemetry schema out of StarCitizen.exe.

WHY THIS EXISTS
  The game's telemetry server has no "reflection" (it will not tell us its schema).
  But the schema is baked into StarCitizen.exe as "serialized FileDescriptorProto"
  blobs - the normal way Google's protobuf library stores a .proto inside a program.
  This script finds those blobs and saves them as one .desc file that SC Betty loads.

SAFETY
  This only READS THE EXE FILE ON DISK, like copying it would. It never touches the
  running game, its memory, or its process (Easy Anti-Cheat rule). Run it with the
  game closed so it doesn't compete for the disk.

Run it after every game patch:
    .venv\\Scripts\\python.exe -m betty extract-schema
    (or double-click "Extract Schema.bat")
"""
import json
import mmap
import os

from google.protobuf import descriptor_pb2

# Every telemetry .proto file name inside the exe starts with this.
NAME_PREFIX = b"sc/game/telemetry/v1/"

# Highest field number a FileDescriptorProto uses (14 = "edition").
MAX_FILE_FIELD = 14


def _read_varint(buf, pos):
    """Read a protobuf 'varint' (a variable-length number). Returns (value, new_pos)."""
    result = shift = 0
    while True:
        if pos >= len(buf) or shift > 63:
            raise ValueError("bad varint")
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7


def _blob_length(buf, start):
    """Walk protobuf fields from `start` and return how many bytes look like one
    FileDescriptorProto.

    protoc writes fields in increasing field-number order, so we stop at the first
    field that is out of order, unknown, or runs past the end of the file.
    """
    pos = start
    last_field = 0
    while pos < len(buf):
        try:
            tag, p = _read_varint(buf, pos)
        except ValueError:
            break
        field, wire = tag >> 3, tag & 7
        if field < 1 or field > MAX_FILE_FIELD or field < last_field:
            break
        if field in (1, 2, 12) and field == last_field:  # name/package/syntax appear once
            break
        if wire == 2:  # length-delimited (strings, sub-messages)
            try:
                n, p = _read_varint(buf, p)
            except ValueError:
                break
            p += n
        elif wire == 0:  # plain number (public_dependency, weak_dependency, edition)
            try:
                _, p = _read_varint(buf, p)
            except ValueError:
                break
        else:
            break
        if p > len(buf):
            break
        pos, last_field = p, field
    return pos - start


def find_descriptors(exe_path):
    """Return {file_name: FileDescriptorProto} for every telemetry .proto found in the exe."""
    found = {}
    with open(exe_path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf:
        pos = 0
        while True:
            pos = buf.find(NAME_PREFIX, pos)
            if pos < 0:
                break
            # A serialized FileDescriptorProto starts with: 0x0A <length> "sc/game/...proto"
            start = pos - 2
            if start >= 0 and buf[start] == 0x0A:
                name_len = buf[start + 1]
                name = bytes(buf[pos:pos + name_len])
                if name.endswith(b".proto"):
                    n = _blob_length(buf, start)
                    try:
                        fdp = descriptor_pb2.FileDescriptorProto.FromString(bytes(buf[start:start + n]))
                    except Exception:
                        fdp = None
                    if fdp is not None and fdp.name == name.decode() and (fdp.message_type or fdp.service):
                        # keep the biggest copy if the exe holds more than one
                        old = found.get(fdp.name)
                        if old is None or old.ByteSize() < fdp.ByteSize():
                            found[fdp.name] = fdp
            pos += len(NAME_PREFIX)
    return found


def game_version(exe_path):
    """Read the game version from build_manifest.id next to Bin64 (e.g. '4.10.201.48085')."""
    manifest = os.path.join(os.path.dirname(os.path.dirname(exe_path)), "build_manifest.id")
    try:
        with open(manifest, encoding="utf-8") as f:
            return json.load(f)["Data"]["Version"]
    except Exception:
        return "unknown-version"


def extract(exe_path, out_dir):
    """Extract the schema from `exe_path` and write a .desc file into `out_dir`. Returns the path."""
    files = find_descriptors(exe_path)
    if not files:
        raise RuntimeError(
            "No telemetry schema found in the exe. CIG may have changed how it is stored; "
            "you can still drop a .proto or .desc file into the schema folder by hand (see README).")
    channel = os.path.basename(os.path.dirname(os.path.dirname(exe_path)))  # LIVE / PTU
    version = game_version(exe_path)
    fds = descriptor_pb2.FileDescriptorSet()
    fds.file.extend(files[name] for name in sorted(files))
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"sc_telemetry_{channel}_{version}.desc")
    with open(out, "wb") as f:
        f.write(fds.SerializeToString())
    return out, files
