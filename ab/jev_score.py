#!/usr/bin/env python3
"""用 JEVnovel 3（aikexue170/jev-novel-3-0.8b-bf16，Apache-2.0）在 CPU 上逐句打分一章。
官方 infer.py 只认 CUDA；这里加载前把 CUDA 检查去掉，加载后转 float32 跑 CPU。
用法：python3 ab/jev_score.py <模型目录> <章节文件>... → ab/reports/jev/<名>.json，并往 jev.tsv 追加一行"""
import sys, re, json, time, pathlib, statistics as st
md = pathlib.Path(sys.argv[1]).resolve()
src = (md / "infer.py").read_text(encoding="utf-8")
src = src.replace('raise RuntimeError("This deployment requires an NVIDIA CUDA GPU.")', 'pass')
src = src.replace('    if not torch.cuda.is_bf16_supported():\n        raise RuntimeError("The selected GPU must support BF16.")\n', '')
src = src.replace('    torch.cuda.set_device(device)\n', '')
src = src.replace('    model.requires_grad_(False)\n', '    model.float()\n    model.requires_grad_(False)\n')
src = src.split('if __name__ == "__main__"')[0]
g = {"__file__": str(md / "infer.py"), "__name__": "jev"}
exec(compile(src, "infer_cpu.py", "exec"), g)
import torch; torch.set_num_threads(4)
t0 = time.time(); P = g["Predictor"](str(md), "cpu"); load = time.time() - t0
out = pathlib.Path("ab/reports/jev"); out.mkdir(parents=True, exist_ok=True)
tsv = pathlib.Path("ab/reports/jev.tsv")
if not tsv.exists(): tsv.write_text("文件\t句数\t跳过\t加载秒\t打分秒\tp_bad均值\t判烂占比(≥0.08)\t≥0.2句数\t最高分\n", encoding="utf-8")
def sents(text):
    body = [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#")]
    res = []
    for para in body:
        res += [s.strip() for s in re.findall(r"[^。！？!?…]+[。！？!?…]*[”」』]?", para) if re.search(r"[一-龥]", s)]
    return res
for f in sys.argv[2:]:
    fp = pathlib.Path(f); ss = sents(fp.read_text(encoding="utf-8"))
    t1 = time.time(); rows, skip = [], 0
    for s in ss:
        try: rows.append(P.scan(s))
        except ValueError: skip += 1
    dt = time.time() - t1
    pb = [r["p_bad"] for r in rows]
    name = fp.parent.name + "_" + fp.stem
    json.dump({"file": f, "load_secs": round(load, 1), "score_secs": round(dt, 1), "rows": rows}, open(out / f"{name}.json", "w"), ensure_ascii=False)
    worst = sorted(rows, key=lambda r: -r["p_bad"])[:5]
    line = f"{f}\t{len(rows)}\t{skip}\t{load:.0f}\t{dt:.0f}\t{st.mean(pb):.3f}\t{sum(p>=0.08 for p in pb)/len(pb):.3f}\t{sum(p>=0.2 for p in pb)}\t{max(pb):.3f}\n"
    with open(tsv, "a", encoding="utf-8") as t: t.write(line)
    print(line.strip()); [print("  最差:", r["p_bad"], r["sentence"][:60]) for r in worst]
    load = 0
