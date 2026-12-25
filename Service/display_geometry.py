"""Keep macOS desktop points, physical backing pixels and Wine coordinates distinct."""
import math, sys

def validate_display_settings(settings):
    w,h=settings['width'],settings['height']
    # Allow landscape as well as portrait, keeping the previous maximum texture budget.
    if any(type(v) is not int or not 1<=v<=7680 for v in (w,h)) or w*h>4320*7680:
        raise ValueError('宽度和高度必须是 1 到 7680 的整数，总像素数不能超过 33,177,600。')
    scale=settings.get('windowScale',1)
    if type(scale) not in (int,float) or not 0<scale<=sys.float_info.max:
        raise ValueError('窗口缩放比例必须大于 0。')

def backing_size(display):
    bounds=display['CG_frame'];mode=display.get('current_mode',{})
    width=mode.get('pixel_width',bounds['width']);height=mode.get('pixel_height',bounds['height'])
    if not all(isinstance(v,(int,float)) and math.isfinite(v) and v>0 for v in (width,height)):
        width,height=bounds['width'],bounds['height']
    return round(width),round(height)

def output_size(display,settings):
    width,height=backing_size(display)
    if settings['fillDisplay']:return width,height
    validate_display_settings(settings)
    bounds=display['CG_frame'];visible=display.get('visible_frame',bounds)
    # Reserve room for the frame and title bar in points, then fit once in
    # backing pixels. Keep this estimate in sync with DisplayChoice.outputSize.
    available_w=max(1,math.floor((visible['width']-8)*width/bounds['width']))
    available_h=max(1,math.floor((visible['height']-32)*height/bounds['height']))
    w,h=settings['width'],settings['height']
    scale=min(settings.get('windowScale',1),available_w/w,available_h/h)
    return max(1,round(w*scale)),max(1,round(h*scale))

def window_coordinates(display,monitor,output):
    """Convert a backing-pixel client size to the matched Wine monitor's units."""
    width,height=backing_size(display);bounds=monitor['bounds']
    return (max(1,round(output[0]*(bounds['right']-bounds['left'])/width)),
            max(1,round(output[1]*(bounds['bottom']-bounds['top'])/height)))

def match_monitor(displays,target,monitors):
    """Infer Wine's coordinate transform from its primary, never assume 2x or order.

    Wine Retina coordinates can be uniformly doubled even for a display left
    of/above the primary. Use the observed primary rectangle as the anchor and
    require an unambiguous match of all four edges of the selected display.
    """
    primary=next((d for d in displays if d.get('main')),None)
    windows=next((m for m in monitors if m.get('primary')),None)
    if primary is None or windows is None:return None
    p=primary['CG_frame'];w=windows['bounds'];t=target['CG_frame']
    if p['width']<=0 or p['height']<=0:return None
    sx=(w['right']-w['left'])/p['width'];sy=(w['bottom']-w['top'])/p['height']
    if not all(math.isfinite(v) and .25<=v<=4 for v in (sx,sy)):return None
    left=w['left']+(t['x']-p['x'])*sx;top=w['top']+(t['y']-p['y'])*sy
    expected=dict(left=left,top=top,right=left+t['width']*sx,bottom=top+t['height']*sy)
    matches=[m for m in monitors if all(abs(m['bounds'][key]-value)<=2 for key,value in expected.items())]
    return matches[0] if len(matches)==1 else None
