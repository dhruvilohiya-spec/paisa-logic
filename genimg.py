#!/usr/bin/env python3
"""Draw one scene picture per beat with SDXL-Turbo, running on the Mac itself.
Usage: .venv-ai/bin/python genimg.py scripts/x.json   -> scenes/<slug>/beatNN.png
"""
import json, sys, pathlib
import torch
from diffusers import AutoPipelineForText2Image

STYLE = ("flat vector illustration, warm colours, bold shapes, soft shading, "
         "clean modern editorial style, vertical poster, no text, no letters")
NEG = "text, letters, words, watermark, logo, blurry, photo, ugly, deformed, extra fingers"

def main():
    path = pathlib.Path(sys.argv[1])
    script = json.loads(path.read_text())
    out = pathlib.Path("scenes") / path.stem
    out.mkdir(parents=True, exist_ok=True)
    pipe = AutoPipelineForText2Image.from_pretrained(
        "stabilityai/sdxl-turbo", torch_dtype=torch.float16, variant="fp16").to("mps")
    for i, b in enumerate(script["beats"]):
        f = out / ("beat%02d.png" % i)
        if f.exists():
            continue
        prompt = "%s, %s" % (b.get("image") or b["query"], STYLE)
        g = torch.Generator("cpu").manual_seed(100 + i)
        img = pipe(prompt=prompt, negative_prompt=NEG, num_inference_steps=4,
                   guidance_scale=0.0, width=576, height=1024, generator=g).images[0]
        img.save(f)
        print("drew", f, flush=True)

main()
