"""Pixel sprites shared by the pop-up scenes and the README banner (tools/banner.py).

Each sprite is a list of rows; each character is a palette key, and '.' is transparent.
"""

PINE = [".....g.....", "....ggg....", "....gGg....", "...ggggg...", "...gGggg...", "..ggggGgg..",
        "..gGggggg..", ".ggggggGgg.", ".gGggggggg.", "ggggGggggGg", "gggggggGggg", ".....t.....",
        ".....t.....", ".....t....."]
PINE_PAL = {"g": "#2f8f43", "G": "#1f6b30", "t": "#7a4a21"}
BURNT_PAL = {"g": "#5f6b3a", "G": "#3a3526", "t": "#4a3420"}
ROUND = ["..lll....", ".lllggg..", "lllggggg.", "llggggggg", "lggggggGg", ".gggggGGg", "..ggggGG.",
         "....tt...", "....tt...", "....tt..."]
ROUND_PAL = {"l": "#7ed36a", "g": "#4fb04a", "G": "#35873a", "t": "#7a4a21"}
BATT = ["kgggggggg..", "kggggggwgyy", "kgggggwwwyy", "kggggggwgyy", "kgggggggg.."]
BATT_PAL = {"y": "#e0b040", "g": "#2bb24c", "k": "#1c5a2c", "w": "#ffffff"}
VBATT = ["..y..", "ggggg", "ggwgg", "gwwwg", "ggwgg", "ggggg", "kkkkk"]
SQ = [".dd..........", "dood.....oo..", "dooo....oooo.", "dooo....okoo.", ".doo...ooooo.", ".dooooooolll.",
      "..ooooooolo..", "..oooooooo...", "...oo..oo....", "...dd..dd...."]
SQ_PAL = {"o": "#c7692b", "d": "#8a4318", "l": "#f0b27a", "k": "#1a1a22", "g": "#2bb24c", "y": "#e0b040"}
FLAME_A = ["..r..", ".ro..", ".oyo.", "royor", "oyyyo", ".oyo."]
FLAME_B = ["..r..", "..or.", ".oyo.", "royor", "oyyyo", ".oyo."]
FLAME_PAL = {"r": "#e63b1a", "o": "#ff7a1a", "y": "#ffd21a"}
NUT = [".nn.", "nddn", "nddn", ".nn."]
NUT_PAL = {"n": "#b8c0cc", "d": "#4a5060"}
BEAR = ["...........ww...", "...wwwww..wwww..", ".wwwwwwwwwwwkww..", "wwwwwwwwwwwwwwwwk",
        "wwwwwwwwwwwwww..", "wssssssssssww...", ".ww.ww...ww.ww..", ".ss.ss...ss.ss.."]
BEAR_PAL = {"w": "#f6f8fb", "s": "#d5deeb", "k": "#1a1a22"}
DUCK = ["......yyyy..", ".....yyyyyy.", ".....yywkyoo", "y....yyyyyoo", "yy...yyyyy..", "yyyyyyyyyyy.",
        "yyyyddddyyy.", ".yyyyddyyyy.", "..yyyyyyyy.."]
DUCK_CROSS = DUCK[:1] + [".....ykkkky."] + DUCK[2:]  # the brow it gets when the water is gone
DUCK_PAL = {"y": "#ffd23a", "d": "#e0a81e", "o": "#ff8a2a", "w": "#ffffff", "k": "#1a1a22"}
PAPER = ["wwwwwwwwwwwwww", "wllllwlllllllw", "eeeeeeeeeeeeee"]
PAPER_PAL = {"w": "#f4f1e6", "l": "#9aa3b5", "e": "#c9c4b2"}
CLOUD = ["...www....", ".wwwwwww..", "wwwwwwwwww", ".wwwwwwww."]
