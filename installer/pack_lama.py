"""Stores LaMa's weights as float16 inside the .onnx, with a Cast back to float32 in front of every use.

Compute stays float32 (ONNX Runtime folds the casts when it loads the model), the file is half the size, and the
output matches the original to within rounding. Used by the installer builds to keep Setup under 400 MB.

  python installer/pack_lama.py lama_fp32.onnx lama_packed.onnx
"""
import sys

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper


def pack(src, dst, min_elems=1024):
    m = onnx.load(src)
    g = m.graph
    casts, keep = [], []
    for init in g.initializer:
        if init.data_type == TensorProto.FLOAT and int(np.prod(init.dims)) >= min_elems:
            a = numpy_helper.to_array(init).astype(np.float16)
            h = numpy_helper.from_array(a, init.name + "__f16")
            keep.append(h)
            casts.append(helper.make_node("Cast", [h.name], [init.name], to=TensorProto.FLOAT,
                                          name=init.name + "__up"))
        else:
            keep.append(init)
    del g.initializer[:]
    g.initializer.extend(keep)
    nodes = list(g.node)
    del g.node[:]
    g.node.extend(casts + nodes)
    onnx.save(m, dst)
    print(f"packed {len(casts)} weight tensors")


if __name__ == "__main__":
    pack(sys.argv[1], sys.argv[2])
