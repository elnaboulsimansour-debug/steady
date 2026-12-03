"""Neural-fill PLUMBING test with a stand-in ONNX model that has LaMa's I/O contract (the real LaMa weights are 200 MB and
download on first use). Checks crop/resize/mask/blend, range handling, and that only holes change."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cv2, numpy as np, onnx
from onnx import TensorProto, helper
from steady import neural_fill as NF
from steady.fill import fill_edges

def stub(path, fill=0.35, scale255=True):
    img = helper.make_tensor_value_info("image", TensorProto.FLOAT, [1, 3, 512, 512]); msk = helper.make_tensor_value_info("mask", TensorProto.FLOAT, [1, 1, 512, 512])
    out = helper.make_tensor_value_info("out", TensorProto.FLOAT, [1, 3, 512, 512])
    one, f, k = (helper.make_tensor(n, TensorProto.FLOAT, [1], [v]) for n, v in (("one", 1.0), ("fill", fill), ("k", 255.0 if scale255 else 1.0)))
    nodes = [helper.make_node("Sub", ["one", "mask"], ["inv"]), helper.make_node("Mul", ["image", "inv"], ["keep"]), helper.make_node("Mul", ["mask", "fill"], ["paint"]),
             helper.make_node("Add", ["keep", "paint"], ["mix"]), helper.make_node("Mul", ["mix", "k"], ["out"])]
    m = helper.make_model(helper.make_graph(nodes, "stub", [img, msk], [out], [one, f, k]), opset_imports=[helper.make_opsetid("", 13)]); m.ir_version = 8
    onnx.save(m, path)

d = tempfile.mkdtemp()
rng = np.random.default_rng(1); frame = cv2.GaussianBlur(rng.integers(0, 255, (540, 960, 3), dtype=np.uint8), (0, 0), 3)
hole = np.zeros((540, 960), bool); hole[:60, :] = True; hole[:, 900:] = True                   # border strips, like real stabilization holes
for scale255 in (True, False):
    p = os.path.join(d, f"stub{int(scale255)}.onnx"); stub(p, 0.35, scale255)
    nf = NF.NeuralFill(p); out = nf(frame, hole)
    inside = out[hole].astype(float).mean(); far = np.abs(out[200:400, 200:700].astype(int) - frame[200:400, 200:700].astype(int)).max()
    print(f"[neural] stub (range {'0-255' if scale255 else '0-1'}, provider {nf.provider}): hole pixels -> mean {inside:.0f} (expected ~{0.35 * 255:.0f}), pixels far from the hole changed by at most {far}")
    assert abs(inside - 0.35 * 255) < 14 and far == 0
# plumbing through the classical fill: nothing covers the hole -> the net paints it
valid = ~hole; res = fill_edges(frame.copy(), valid, iter([]), neural=nf)
assert abs(res[hole].astype(float).mean() - 0.35 * 255) < 14
print("[neural] fill_edges() hands uncovered holes to the network and keeps everything else untouched; download/availability helpers:", NF.runtime_available(), NF.available())
print("NEURAL PLUMBING PASS")
