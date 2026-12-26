"""How the pages look.

Guests see Moonlight's look (its colours, Nunito, soft white cards). The home
page sits inside Home Assistant, so it uses Home Assistant's own colours.
"""

from __future__ import annotations

from html import escape as e

MOONLIGHT = """
@font-face{font-family:"Nunito";font-weight:200 1000;font-display:swap;src:url(/guest/nunito.woff2) format("woff2")}
:root{color-scheme:light dark;--bg:#f7f5f2;--card:#fff;--ink:#22252e;--soft:#696d79;--line:#e9e4dc;--go:#5c6ae0;--go2:#7f5fe6;--on:#fff;--chosen:#eef0fe;--bad:#c22f45;--badbg:#fde8eb;--r:1.2rem;--btn:999px;--w:800;
--shadow:0 1px 2px rgba(40,32,20,.06),0 5px 16px rgba(40,32,20,.05);--font:"Nunito",ui-rounded,system-ui,sans-serif}
@media(prefers-color-scheme:dark){:root{--bg:#121318;--card:#1d1f27;--ink:#eceef3;--soft:#9a9eab;--line:#2f323d;--chosen:rgba(125,138,244,.18);--bad:#ff8c9b;--badbg:rgba(224,71,91,.18);--shadow:0 1px 2px rgba(0,0,0,.35),0 5px 16px rgba(0,0,0,.25)}}
"""
HOME_ASSISTANT = """
:root{color-scheme:light dark;--bg:#fafafa;--card:#fff;--ink:#141414;--soft:#5e5e5e;--line:#e0e0e0;--go:#00789e;--go2:#00789e;--on:#fff;--chosen:#e6f4f9;--bad:#b3261e;--badbg:#fbe9e7;--r:12px;--btn:999px;--w:500;
--shadow:0 0 0 1px #e0e0e0;--font:Roboto,"Noto Sans",system-ui,sans-serif}
@media(prefers-color-scheme:dark){:root{--bg:#111;--card:#1c1c1c;--ink:#e1e1e1;--soft:#9b9b9b;--line:#333;--chosen:#12303a;--bad:#ff8a80;--badbg:#3a1c1a;--shadow:0 0 0 1px #333}}
"""
BASE = """
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.45 var(--font);-webkit-font-smoothing:antialiased}
main{max-width:460px;margin:0 auto;padding:28px 20px 40px}
main.wide{max-width:680px}
h1{font-size:28px;line-height:1.15;font-weight:var(--w);margin:0 0 6px}
h2{font-size:18px;font-weight:var(--w);margin:28px 0 10px}
p{margin:0 0 14px}.soft{color:var(--soft);font-size:15px}
a{color:inherit;font-weight:700}
.mark{display:block;width:56px;height:56px;margin:0 0 20px}
.card{background:var(--card);border-radius:var(--r);box-shadow:var(--shadow);padding:18px;margin:18px 0 0}
label.f,legend{display:block;font-weight:var(--w);margin:0 0 8px;padding:0}
input[type=text]{width:100%;font:inherit;font-weight:700;min-height:52px;padding:0 16px;border:1.5px solid var(--line);border-radius:.8rem;background:var(--card);color:var(--ink);margin-bottom:22px}
fieldset{border:0;padding:0;margin:0;min-width:0}
.opts{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}
.opt{position:relative;display:block}
.opt input{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:pointer}
.opt span{display:flex;flex-direction:column;align-items:center;justify-content:center;line-height:1.25;min-height:58px;height:100%;padding:4px 6px;font-size:16px;border:1.5px solid var(--line);border-radius:.8rem;font-weight:700;text-align:center}
.opt input:checked+span{border-color:var(--go);background:var(--chosen);box-shadow:inset 0 0 0 1px var(--go)}
.opt input:focus-visible+span,input[type=text]:focus-visible,select:focus-visible,button:focus-visible,a:focus-visible{outline:3px solid var(--go);outline-offset:2px}
.opt:last-child:nth-child(odd){grid-column:1/-1}
.opt small{font-size:14px;font-weight:600;color:var(--soft)}
.dates{margin-top:16px}
@supports selector(:has(a)){.dates{display:none}form:has(input[value=date]:checked) .dates{display:block}}
select{width:100%;font:inherit;font-weight:700;min-height:52px;padding:0 14px;border:1.5px solid var(--line);border-radius:.8rem;background:var(--card);color:var(--ink)}
.tick{display:flex;gap:12px;align-items:flex-start;margin:20px 0 0;font-weight:700;cursor:pointer}
.tick input{width:24px;height:24px;margin:0;flex:none;accent-color:var(--go)}
.tick small{display:block;font-size:14px;font-weight:600;color:var(--soft)}
.notice{margin-top:18px}
button{font:inherit;font-weight:var(--w);border:0;border-radius:var(--btn);min-height:44px;padding:0 20px;background:var(--go);color:var(--on);cursor:pointer}
.ask button{width:100%;min-height:54px;margin-top:20px;background:linear-gradient(135deg,var(--go),var(--go2))}
button.quiet{background:none;color:var(--ink);box-shadow:inset 0 0 0 1.5px var(--line)}
.err{border-radius:.7rem;padding:10px 14px;background:var(--badbg);color:var(--bad);font-weight:700;margin:14px 0 0}
.row{background:var(--card);border-radius:var(--r);box-shadow:var(--shadow);padding:16px;margin-bottom:10px}
.row form{display:inline-block;margin:12px 8px 0 0}
"""


def mark(state: str) -> str:
    """The tile at the top of each guest page: WiFi waves, or how it went."""
    inner = {
        "wifi": '<path d="M7.5 14a12 12 0 0117 0M11 18a7 7 0 0110 0"/><circle cx="16" cy="22.4" r="1.7" fill="#fff" stroke="none"/>',
        "wait": '<circle cx="16" cy="16" r="8.2"/><path d="M16 11.5V16l3 2"/>',
        "yes": '<path d="M9.5 16.8l4.4 4.4 8.8-9.6"/>',
        "no": '<path d="M11 11l10 10M21 11L11 21"/>',
    }[state]
    return (
        '<svg class="mark" viewBox="0 0 32 32" aria-hidden="true"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#7c8cf8"/><stop offset="1" stop-color="#b38cf0"/></linearGradient></defs>'
        '<rect width="32" height="32" rx="9" fill="url(#g)"/>'
        f'<g fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">{inner}</g></svg>'
    )


def page(title: str, body: str, theme: str = MOONLIGHT, refresh: str = "", wide: bool = False) -> bytes:
    meta = f'<meta http-equiv="refresh" content="{e(refresh)}">' if refresh else ""
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(title)}</title>'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">{meta}<style>{theme}{BASE}</style></head>'
        f'<body><main{" class=wide" if wide else ""}>{body}</main></body></html>'
    ).encode()
