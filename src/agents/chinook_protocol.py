import re
import html as htmllib

CHINOOK_POST_URL = 'http://games.cs.ualberta.ca/cgi-bin/chinook.cgi'

# Chinook numbers the 32 playable squares 1..32; CTOM maps that number (as a
# string) to a 'rowcol' string, MTOC is the reverse. Used to translate between
# Chinook's move strings and the engine's (row, col) paths.
CTOM = {
    "1": "01",
    "2": "03",
    "3": "05",
    "4": "07",

    "5": "10",
    "6": "12",
    "7": "14",
    "8": "16",

    "9": "21",
    "10": "23",
    "11": "25",
    "12": "27",

    "13": "30",
    "14": "32",
    "15": "34",
    "16": "36",

    "17": "41",
    "18": "43",
    "19": "45",
    "20": "47",

    "21": "50",
    "22": "52",
    "23": "54",
    "24": "56",

    "25": "61",
    "26": "63",
    "27": "65",
    "28": "67",

    "29": "70",
    "30": "72",
    "31": "74",
    "32": "76",
}

# key becomes value and value becomes key
MTOC = {v: k for k, v in CTOM.items()}

H1_RE     = re.compile(r'<h1>(.*?)</h1>',                              re.IGNORECASE | re.DOTALL)
FORM_RE   = re.compile(r'<form[^>]+action="([^"]+)"',                  re.IGNORECASE)
SELECT_RE = re.compile(r'<select[^>]+name="u_move"[^>]*>(.*?)</select>', re.IGNORECASE | re.DOTALL)
OPTION_RE = re.compile(r'<option[^>]*>([^<\n]*)',                      re.IGNORECASE)
INPUT_RE  = re.compile(r'<input([^>]*)>',                              re.IGNORECASE | re.DOTALL)
ATTR_RE   = re.compile(r'(\w+)\s*=\s*"([^"]*)"')
MOVE_RE   = re.compile(r'(\d{1,2}(?:[-x]\d{1,2})+)')
ANALYSIS_RE = re.compile(r"<b>Chinook's analysis:</b>\s*<i>(.*?)</i>", re.IGNORECASE | re.DOTALL)
TAG_RE      = re.compile(r'<[^>]+>')


def chinook_to_path(s: str) -> list[tuple]:
    parts = re.split(r'[-x]', s.strip())
    path  = []
    for sq in parts:
        n  = str(int(sq)) # strip leading zeros to match CTOM keys
        ij = CTOM[n]
        path.append((int(ij[0]), int(ij[1])))
    return path


def path_to_chinook(path: list[tuple]) -> str:
    # chinook's UI uses '-' for both walks and captures, so we always emit '-'.
    nums = [int(MTOC[f'{i}{j}']) for (i, j) in path]
    return '-'.join(f'{n:02d}' for n in nums)


def parse_game_page(html: str) -> dict:
    h1_m = H1_RE.search(html)
    h1   = htmllib.unescape(h1_m.group(1)) if h1_m else ''

    form_m = FORM_RE.search(html)
    action = form_m.group(1) if form_m else CHINOOK_POST_URL

    hidden = {}
    for m in INPUT_RE.finditer(html):
        attrs = dict(ATTR_RE.findall(m.group(1)))
        if attrs.get('type') == 'hidden' and 'name' in attrs:
            hidden[attrs['name']] = attrs.get('value', '')

    options = []
    sel_m = SELECT_RE.search(html)
    if sel_m:
        for opt in OPTION_RE.finditer(sel_m.group(1)):
            text = htmllib.unescape(opt.group(1)).strip()
            mm   = MOVE_RE.match(text)
            if mm:
                options.append(mm.group(1))

    chinook_move = None
    if 'I move' in h1 or 'I jump' in h1:
        mm = MOVE_RE.search(h1)
        if mm:
            chinook_move = mm.group(1)

    analysis = None
    am = ANALYSIS_RE.search(html)
    if am:
        analysis = TAG_RE.sub('', htmllib.unescape(am.group(1))).strip()

    return {
        'h1':           re.sub(r'\s+', ' ', h1).strip(),
        'action':       action,
        'hidden':       hidden,
        'options':      options,
        'chinook_move': chinook_move,
        'analysis':     analysis,
    }
