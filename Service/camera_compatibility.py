"""Camera bridge session and temporary conflicting mod settings."""
import re
import tomllib
from pathlib import Path
import dnfile
import pefile
from game_identity import literal
from storage import decode_text, ini_set

CONFIG='Sinmai-Assist/config.yml'
CAMERA_FLAGS=(
    ('GameSystem.CustomCameraId','Disabled',True),
    ('Tweaks.TimeSaving.CheckSkip','SkipStartupCameraCheck',False),
)


def checked_session(value):
    """Never let an endpoint name a remote host or enter launch arguments."""
    if value is None:return None
    # A shared source uses the original session format. A second endpoint
    # always belongs to the scanner and must be on another loopback port.
    endpoints=value.split(',') if isinstance(value,str) and len(value)<=77 else []
    if not 1<=len(endpoints)<=2 or any(
            not re.fullmatch(r'[1-9][0-9]{3,4}:[0-9a-f]{32}',item)
            or not 1024<=int(item.split(':')[0])<=65535 for item in endpoints
    ) or len({item.split(':')[0] for item in endpoints})!=len(endpoints):
        raise ValueError('摄像头连接无效，请重新启动游戏。')
    return value


def native_camera_config(text):
    """Only for an opted-in launch. Keep the original startup camera check."""
    for section,key,value in CAMERA_FLAGS:
        if re.search(r'(?im)^[ \t]*\['+re.escape(section)+r'\][ \t]*(?:#.*)?\r?$',text):
            text=ini_set(text,section,key,str(value).lower())
    return text


def restore_camera_fields(original,live):
    """Undo session camera overrides after a mod reformats its TOML on disk."""
    def table(doc,section):
        for part in section.split('.'):
            if not isinstance(doc,dict):return None
            doc=doc.get(part)
        return doc if isinstance(doc,dict) else None

    try:
        before=decode_text(original)[0]
        text,encoding=decode_text(live)
        initial=tomllib.loads(before)
        applied=tomllib.loads(native_camera_config(before))
        expected=tomllib.loads(text)
        lines=text.splitlines(keepends=True)
        for section,key,temporary in CAMERA_FLAGS:
            old=table(initial,section)
            current=table(expected,section)
            if old is None or current is None or current.get(key) is not temporary:continue
            if (table(applied,section) or {}).get(key) is not temporary:continue
            if key in old and (not isinstance(old[key],bool) or old[key] is temporary):continue
            # Only edit one unambiguous scalar under the exact table header.
            in_table=False
            matches=[]
            for i,line in enumerate(lines):
                if line.lstrip().startswith('['):
                    in_table=bool(re.fullmatch(r'\s*\['+re.escape(section)+r'\]\s*(?:#.*)?',line.rstrip()))
                elif in_table:
                    m=re.fullmatch(r'([ \t]*'+re.escape(key)+r'[ \t]*=[ \t]*)(true|false)([ \t]*(?:#[^\r\n]*)?)(\r?\n)?',line)
                    if m:matches.append((i,m))
            if len(matches)!=1:continue
            i,m=matches[0]
            if key in old:
                lines[i]=m[1]+str(old[key]).lower()+m[3]+(m[4] or '')
                current[key]=old[key]
            else:
                lines[i]=m[3]+(m[4] or '') if m[3].strip() else ''
                del current[key]
        result=''.join(lines)
        if tomllib.loads(result)==expected:return result.encode(encoding)
    except (ValueError,UnicodeError):
        pass
    return live


def affected_mod(path):
    if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=32*1024*1024:return False
    try:
        with dnfile.dnPE(str(path),clr_lazy_load=True) as image:
            tables=image.net.mdtables
            rows={(str(t.TypeNamespace),str(t.TypeName)):t for t in tables.TypeDef}
            build=rows.get(('SinmaiAssist','BuildInfo'))
            camera=rows.get(('SinmaiAssist.Common','CustomCameraId'))
            if not build or not camera:return False
            commit=literal(tables,build,'CommitHash',14)
            return bool(commit and commit.decode('utf-16-le').lower() in ('787a437','787a4376b3b6642c4ce6622aad5ba3db28ab31de'))
    except (AttributeError,IndexError,TypeError,ValueError,OSError,pefile.PEFormatError):return False


def _block(text, key, indent=None):
    """Find one ordinary block mapping from the mod's own YAML serializer."""
    pattern=r'(?m)^( *)(?! )'+re.escape(key)+r':[ \t]*(?:#[^\r\n]*)?\r?$'
    found=[m for m in re.finditer(pattern,text) if indent is None or len(m[1])==indent]
    if len(found)!=1:return None
    start=found[0].end();prefix=len(found[0][1]);end=len(text)
    for row in re.finditer(r'(?m)^( *)([^ \t\r\n#][^\r\n]*)',text[start:]):
        if len(row[1])<=prefix:
            end=start+row.start();break
    return start,end


def disable_camera_override(data):
    text,encoding=decode_text(data)
    if re.search(r'(?m)^(?:---|\.\.\.)(?:[ \t\r]|$)',text):return None
    common=_block(text,'common',0)
    if not common:return None
    start,end=common; section=text[start:end]
    keys=[len(m[1]) for m in re.finditer(r'(?m)^( +)[A-Za-z_][\w-]*:',section)]
    if not keys:return None
    camera=_block(section,'customCameraId',min(keys))
    if not camera:return None
    a,b=camera; target=section[a:b]
    keys=[len(m[1]) for m in re.finditer(r'(?m)^( +)[A-Za-z_][\w-]*:',target)]
    if not keys:return None
    pattern=r'(?mi)^ {'+str(min(keys))+r'}enable:[ \t]*(true|false)(?=[ \t]*(?:#[^\r\n]*)?\r?$)'
    values=list(re.finditer(pattern,target))
    if len(values)!=1 or values[0][1].lower()!='true':return None
    lo,hi=values[0].span(1);loc=start+a
    return (text[:loc+lo]+'false'+text[loc+hi:]).encode(encoding)


def launch_override(package):
    package=Path(package).resolve()
    config=package/CONFIG
    if config.resolve()!=config or not config.is_file() or not 0<config.stat().st_size<=1024*1024:return None
    mod=package/'Mods/Sinmai-Assist.dll'
    if mod.resolve()!=mod or not affected_mod(mod):return None
    return disable_camera_override(config.read_bytes())
