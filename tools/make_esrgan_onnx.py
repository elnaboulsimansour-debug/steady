"""Converts the official Real-ESRGAN *compact* weights (SRVGGNetCompact, .pth) into ONNX files WITHOUT PyTorch.

    python tools/make_esrgan_onnx.py realesr-general-x4v3.pth assets/models/realesr-general-x4v3.onnx

The .pth is a zip holding a pickle whose tensors point at raw little-endian storages; a tiny custom
unpickler reads them into numpy, then the graph (conv/PReLU chain, pixel shuffle, nearest-upsampled
skip) is assembled with onnx.helper. Verified against the weights' shapes; the app checks the result by
PSNR against bicubic (tests_upscale.py)."""
import io
import os
import pickle
import sys
import zipfile
from collections import OrderedDict

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

DTYPES = {"FloatStorage": np.float32, "HalfStorage": np.float16, "DoubleStorage": np.float64,
          "LongStorage": np.int64, "IntStorage": np.int32, "ByteStorage": np.uint8}


def load_pth(path):
    z = zipfile.ZipFile(path)
    names = z.namelist()
    root = names[0].split("/")[0]
    raw = {}

    class Storage:
        def __init__(self, dtype):
            self.dtype = dtype

    def rebuild(storage, offset, size, stride, *_):
        key, dtype = storage
        if key not in raw:
            raw[key] = np.frombuffer(z.read(f"{root}/data/{key}"), dtype=dtype)
        arr = raw[key]
        size, stride = tuple(size), tuple(stride)
        if not size:
            return np.array(arr[offset], dtype=arr.dtype)
        a = np.lib.stride_tricks.as_strided(arr[offset:], shape=size, strides=tuple(s * arr.itemsize for s in stride))
        return np.ascontiguousarray(a)

    class U(pickle.Unpickler):
        def find_class(self, mod, name):
            if name in DTYPES:
                return Storage(DTYPES[name])
            if name == "_rebuild_tensor_v2":
                return rebuild
            if (mod, name) == ("collections", "OrderedDict"):
                return OrderedDict
            if name in ("_rebuild_parameter",):
                return lambda data, *a: data
            raise pickle.UnpicklingError(f"{mod}.{name}")

        def persistent_load(self, pid):
            _, storage, key, _loc, _numel = pid
            return (key, storage.dtype)

    obj = U(io.BytesIO(z.read(f"{root}/data.pkl"))).load()
    if isinstance(obj, dict) and ("params" in obj or "params_ema" in obj):
        obj = obj.get("params_ema", obj.get("params"))
    return {k: np.asarray(v, dtype=np.float32) for k, v in obj.items()}


def build(sd, scale=4):
    """SRVGGNetCompact: body = conv, prelu, [conv, prelu]*n, conv(feat->3*scale^2); out = pixel_shuffle + nearest(x)."""
    keys = sorted({int(k.split(".")[1]) for k in sd if k.startswith("body.")})
    nodes, inits = [], []
    x = "input"
    cur = x
    for i in keys:
        w = sd.get(f"body.{i}.weight")
        if w.ndim == 4:                                         # conv
            inits.append(numpy_helper.from_array(w, f"w{i}"))
            inits.append(numpy_helper.from_array(sd[f"body.{i}.bias"], f"b{i}"))
            nodes.append(helper.make_node("Conv", [cur, f"w{i}", f"b{i}"], [f"c{i}"], kernel_shape=[3, 3], pads=[1, 1, 1, 1]))
            cur = f"c{i}"
        else:                                                   # PReLU slope (feat,)
            inits.append(numpy_helper.from_array(w.reshape(-1, 1, 1), f"s{i}"))
            nodes.append(helper.make_node("PRelu", [cur, f"s{i}"], [f"p{i}"]))
            cur = f"p{i}"
    nodes.append(helper.make_node("DepthToSpace", [cur], ["shuf"], blocksize=scale, mode="CRD"))
    inits.append(numpy_helper.from_array(np.array([1, 1, scale, scale], np.float32), "up_scales"))
    nodes.append(helper.make_node("Resize", [x, "", "up_scales"], ["base"], mode="nearest"))
    nodes.append(helper.make_node("Add", ["shuf", "base"], ["output"]))
    g = helper.make_graph(nodes, "realesr_compact", [helper.make_tensor_value_info(x, TensorProto.FLOAT, ["N", 3, "H", "W"])],
                          [helper.make_tensor_value_info("output", TensorProto.FLOAT, ["N", 3, "H4", "W4"])], inits)
    m = helper.make_model(g, producer_name="steady", opset_imports=[helper.make_opsetid("", 17)])
    m.ir_version = 8
    onnx.checker.check_model(m)
    return m


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    sd = load_pth(src)
    print(f"{len(sd)} tensors, e.g. {list(sd)[:2]} {sd[list(sd)[0]].shape}")
    m = build(sd)
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    onnx.save(m, dst)
    print("wrote", dst, os.path.getsize(dst) // 1024, "KB")
