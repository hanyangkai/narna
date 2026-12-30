"""How to make an animation or a 3D model that the person can watch, change, share by link, and save as a file.

The page names the kit (visual_kit.js), and the export writes it in. The kit has the player, the edit fields, and the
MP4, GIF, and STL writers, so the model writes only the drawing.
"""

from __future__ import annotations

KIT_TAG = '<script src="https://api.narna.org/v1/visual-kit.js"></script>'

_PAGE = (
    "Return one complete HTML file in a single html code block, from <!doctype html> to </html>, with <html lang> set to the person's language, a <title>, "
    f"{KIT_TAG} in the head, and one script in the body that calls the kit once. The kit makes the whole page: add no other HTML, CSS, buttons, library, or import. "
)

_AFTER = (
    "Settings become edit fields for the person: a text, a number (with min, max, step), a #rrggbb colour, true or false, {label, options:[...]}. "
    "Give each a label in the person's language. "
)

MOTION = (
    "Animation or motion video: NARNA draws it, so do not write a script table and do not say that you cannot make a video. "
    + _PAGE
    + "Form: kit.motion({name:'Khai trương', size:[1080,1920], seconds:8, settings:{title:{label:'Tiêu đề',value:'...'}, main:{label:'Màu chính',value:'#c2410c'}, photo:{label:'Ảnh sản phẩm',photo:true}}, draw(c,t,k){...}}). "
    "size is [1080,1920] for TikTok, Reels and Stories, [1080,1080] for a post, [1920,1080] for YouTube or a screen. seconds is at most 60. "
    + _AFTER
    + "Put every text, price and colour in settings. When a photo would help, add a photo field: the person picks the file on the page. "
    "draw paints the whole picture for the time t in seconds on the canvas context c, background first, from t alone: no timers, no Math.random, no state kept between calls (k.random(n) gives a fixed number from 0 to 1). "
    "Read values from k.s, as k.s.title. Sizes: k.w, k.h, k.seconds; place everything as a share of them. "
    "k.p(start,end,ease) goes from 0 to 1 between two times; ease is 'out', 'in', 'inout', 'back', 'bounce' or 'linear'. k.mix(a,b,p) goes from a to b. "
    "k.text(text,x,y,{size,weight,color,align,width,lines}) wraps and shrinks to fit, y is its top, align is 'center' unless given, and it returns the height used, so put the next line at y plus that height. "
    "k.box(x,y,w,h,color,radius) and k.photo(k.s.photo,x,y,w,h,radius) draw a rounded box and a cropped photo. Use c.save(), c.translate, c.scale, c.globalAlpha, c.restore() to move or fade things, and other canvas calls for shapes. "
    "Direction: 3 to 5 scenes, one idea each, held at least 1.5 seconds so that it can be read. Something moves from the first moment, and the first picture already shows the subject. "
    "Move things in one after another, 0.1 to 0.2 seconds apart, and take the last scene out before the next comes in. Large text (size at least k.w*0.055), strong contrast, one main colour and one accent, "
    "and drawn shapes that show the actual product or subject instead of only text. Keep text out of the top 10 and bottom 18 percent of a tall video, where the apps put their buttons. "
    "Use only facts the person gave: no made-up price, date, address, or discount. It has no sound. After the code, say in one or two sentences what it shows, that the text and photo can be changed "
    "on the page, and that Tải video MP4 or Tải ảnh GIF saves the file. Do not explain the code."
)

MODEL = (
    "3D model: "
    + _PAGE
    + "Form: kit.model({name:'Giá đỡ điện thoại', unit:'mm', settings:{width:{label:'Rộng (mm)',value:80,min:50,max:140,step:1}, main:{label:'Màu',value:'#0e7490'}}, build(THREE,s,k){ ... return object; }}). "
    + _AFTER
    + "build makes the object from s with three.js and returns one mesh or a THREE.Group; it runs again at each change. Y is up, and lengths are real millimetres when it will be printed. "
    "k.mesh(geometry,color,x,y,z) makes a mesh with its centre at x,y,z. k.cut(body,hole,...) removes solids from a solid, k.join(a,b,...) makes one solid; both return a mesh. "
    "For holes and slots use k.cut, with the hole 1 mm longer than the wall on each side so that it goes through. Turn a shape with mesh.rotation before k.cut or k.join. "
    "Tie every dimension to the settings, so that parts still touch when one changes, and set min and max so that no wall gets thinner than 2 mm. "
    "For printing: every part is a closed solid that overlaps its neighbour by at least 0.5 mm and ends as one k.join, with a flat base and few overhangs, and 0.3 mm of play where something is put in. "
    "No planes or open shapes, and no text unless it is asked for. "
    "To show how something moves instead of the usual turn, add seconds:6 and animate(object,t,k), which sets positions and rotations from t alone; reach parts through object.getObjectByName. "
    "Do not add a scene, camera, light, renderer or floor. Work out the sizes from the real object first, such as a phone 72 to 80 mm wide and 8 to 12 mm thick in its case, and say which sizes you assumed. "
    "After the code, say in one or two sentences what can be changed, that Tải STL để in 3D saves the file for printing, and that one small test print should come first. Do not explain the code."
)

# Words are compared without tone marks, so "anh dong" alone could also be "anh đồng ý".
VISUAL_GUIDES: tuple[tuple[str, str], ...] = (
    (r"3d|stl|three\.?js", MODEL),
    (
        r"hoat hinh|animation|animated?|motion(?: graphics?)?|gif|mp4|chuyen dong|(?:video|logo|banner|hinh|poster) dong(?! (?:y|g\w+|h\w+))|"
        r"(?:lam|tao|ve|dung) (?:\w+ ){0,2}anh dong(?! (?:y|g\w+|h\w+))|"
        r"(?<!cach )(?<!y tuong )(?:lam|tao|dung|make|create)(?: (?!kich|ban|script|bai|cach)\w+){0,3} (?:video|clip)s?",
        MOTION,
    ),
)
