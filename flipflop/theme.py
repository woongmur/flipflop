"""LCD colors from lit background to full ink. Every front end uses these.

A page may set `canvas.palette` to one of the alternates below for its own look;
the front ends read the palette per frame, so the swap is seamless.
"""
PALETTE = ("#35e0c2", "#27a994", "#1a7265", "#071c19")   # the FLIPFLOP mint, level 0..3
# Android prep: a near-black screen that mint fills from the left.
INFECT = ("#05100e", "#0e342d", "#1cae92", "#4bf2d4")
# iOS prep: a near-black screen that red cracks spread across.
FRACTURE = ("#0a0405", "#3d0f0b", "#a8261a", "#ff4234")
