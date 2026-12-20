"""Bounded PDFium operations. PDFium cannot be called concurrently."""
from contextlib import contextmanager, closing
from pathlib import Path
from threading import RLock
from ctypes import byref, create_string_buffer, c_int
import base64
import io
import math

import pypdfium2 as pdf
import pypdfium2.raw as raw

_lock = RLock()


@contextmanager
def document(source):
    # Keep native objects, children and their finalizers under the same lock.
    with _lock:
        if isinstance(source, Path):
            with source.open("rb") as stream:
                header = stream.read(1024)
                stream.seek(max(0, source.stat().st_size - 4096))
                if b'%PDF-' not in header or b'%%EOF' not in stream.read(4096):
                    raise ValueError('Incomplete PDF')
        if isinstance(source, bytes):
            if b'%PDF-' not in source[:1024] or b'%%EOF' not in source[-4096:]:
                raise ValueError('Incomplete PDF')
        try:
            with closing(pdf.PdfDocument(source)) as doc:
                if not len(doc) or raw.FPDF_GetSecurityHandlerRevision(doc) >= 0:
                    raise ValueError('Empty or protected PDF')
                yield doc
        except pdf.PdfiumError as exc:
            raise ValueError('Unreadable PDF') from exc


def extract(doc, index):
    with closing(doc[index]) as page, closing(page.get_textpage()) as text:
        if text.count_chars() > 450000:
            raise ValueError('Excessive page content')
        result = text.get_text_bounded().replace('\r\n', '\n').strip()
        if not result and raw.FPDFPage_CountObjects(page):
            raise ValueError('No extractable text')
        return result


def jpeg(page, size, clip=None):
    w, h = page.get_size()
    left, bottom, right, top = clip or (0, 0, w, h)
    longest = max(right-left, top-bottom)
    if not math.isfinite(longest) or min(right-left, top-bottom)<1:
        raise ValueError('Invalid page dimensions')
    scale = min(4, (size-1)/longest)
    if max(w,h)*scale>32000:
        raise ValueError('Invalid render scale')
    with closing(page.render(scale=scale, crop=(left,bottom,w-right,h-top),
                             rev_byteorder=True, draw_annots=False)) as bitmap:
        image = bitmap.to_pil().convert('RGB')
    out = io.BytesIO()
    image.save(out, 'JPEG', quality=85)
    return out.getvalue(), image.width, image.height


def page_image(doc, i, edge):
    with closing(doc[i]) as page:
        data,w,h = jpeg(page,edge)
    return dict(kind='pdf_page',page=i+1,mime='image/jpeg',width=w,height=h,
                caption=None,base64=base64.b64encode(data).decode('ascii'))


def annotations(doc, page, text):
    cursor = c_int()
    link = raw.FPDF_LINK()
    rect = raw.FS_RECTF()
    for _ in range(256):
        if not raw.FPDFLink_Enumerate(page, byref(cursor), byref(link)):
            break
        action = raw.FPDFLink_GetAction(link)
        if not action or raw.FPDFAction_GetType(action)!=raw.PDFACTION_URI:
            continue
        length = raw.FPDFAction_GetURIPath(doc, action, None, 0)
        if not 1 < length <= 2049 or not raw.FPDFLink_GetAnnotRect(link, byref(rect)):
            continue
        buf = create_string_buffer(length)
        if raw.FPDFAction_GetURIPath(doc,action,buf,length)!=length:
            continue
        uri = buf.value.decode('utf8','replace')
        label = text.get_text_bounded(rect.left,rect.bottom,rect.right,rect.top).strip()
        line = text.get_text_bounded(0,rect.bottom,page.get_width(),rect.top).strip()
        yield label, line, uri


def front_pages(doc):
    for index in range(min(2,len(doc))):
        with closing(doc[index]) as page, closing(page.get_textpage()) as text:
            body = text.get_text_bounded().replace('\r\n','\n')
            yield body, list(annotations(doc,page,text))


def cover(path):
    """Score the embedded figures at thumbnail resolution before rendering the best one."""
    from PIL import ImageStat
    best, candidate = -1, None
    with document(Path(path)) as doc:
        count=0
        for n in range(min(5,len(doc))):
            with closing(doc[n]) as page:
                if page.get_rotation():continue
                w,h=page.get_size()
                for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE],max_depth=2):
                    count+=1
                    if count>28:break
                    try:
                        width,height=obj.get_px_size()
                        if min(width,height)<170 or width*height>16000000:continue
                        x,y,r,t=obj.get_bounds()
                        box=max(x,0),max(y,0),min(r,w),min(t,h)
                        bw,bh=box[2]-box[0],box[3]-box[1]
                        if min(bw,bh)<42 or not .65<bw/bh<4.4:continue
                        with closing(obj.get_bitmap()) as bmp:
                            # resize creates owned pixels before releasing PDFium's foreign buffer.
                            bmp.warn_on_close=False
                            with bmp.to_pil() as view:
                                thumb=view.resize((40,25),reducing_gap=2).convert('RGB')
                                pixels=list(thumb.get_flattened_data())
                                white=sum(min(px)>232 for px in pixels)/1000
                                variation=sum(ImageStat.Stat(thumb).stddev)/3
                                score=min(0,len(set(pixels))-370)/3+(1-white)*85+min(55,variation)+min(20,width/35)-abs(bw/bh-1.9)*10-n*5
                                if score>best:
                                    best,candidate=score,(n,box)
                                    matrix=obj.get_matrix()
                                    if score>47 and not matrix.b and not matrix.c and min(matrix.a,matrix.d)>0:
                                        factor=min(1,760/width,580/height)
                                        candidate=view.resize((round(width*factor),round(height*factor)),reducing_gap=2).convert('RGB')
                    except (pdf.PdfiumError,ValueError,OverflowError,KeyError):continue
                    if best>145:break
            if best>145 or count>28:break
        if best>47:
            if not isinstance(candidate,tuple):
                output=io.BytesIO()
                candidate.save(output,'JPEG',quality=86)
                return output.getvalue()
            with closing(doc[candidate[0]]) as page:
                return jpeg(page,760,candidate[1])[0]
        with closing(doc[0]) as page:
            return jpeg(page,540)[0]
