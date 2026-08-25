"""
ocr/extractor.py
-----------------
Yeh module label ki image (ya ek product ki multiple side-photos) leta hai
aur extracted text + bounding boxes deta hai.

Design decisions (aur kyun):

1. SPEED: Multiple side-photos ka OCR ThreadPoolExecutor se PARALLEL chalta
   hai (sequential nahi). Tesseract ek external subprocess hai, isliye Python
   ka GIL isko block nahi karta - 3 photos upload karne pe woh teeno roughly
   ek hi time mein process hoti hain, 3x time nahi lagta.
   Image bhi zyada bada nahi banate (max 1600px width) kyunki bahut bada
   image OCR ko dhीma kar deta hai bina accuracy mein utna fayda diye.
   Heavy denoising (fastNlMeansDenoising) hata di hai - woh sabse slow step
   tha; uski jagah bilateralFilter use kiya hai jo kaafi tez hai aur edges
   (jo text ke liye zaroori hain) ko blur nahi karta.

2. ACCURACY:
   a) Orientation auto-correct - agar photo ulti ya 90 degree ghumi hui hai
      (mobile se photo lete waqt aksar hota hai), Tesseract ka OSD (Orientation
      and Script Detection) use karke usko seedha kar dete hain OCR se pehle.
   b) CLAHE (adaptive contrast enhancement) - glossy/colorful packaging pe
      text aur background ka contrast kam hota hai; CLAHE local contrast
      badhata hai bina poori image ko over-expose kiye.
   c) 2 preprocessing variants try karte hain (CLAHE+Otsu, aur plain
      contrast-stretched grayscale) aur jiska Tesseract confidence zyada ho
      wo use hota hai - isse simple plain-background label aur busy/glossy
      packaging dono handle ho jaate hain, bina bahut slow hue.

IMPORTANT REALITY CHECK: Agar photo bahut blurry hai, bahut choti hai, ya
bahut zyada glare/reflection hai, koi bhi preprocessing usse perfect text
nahi bana sakta - garbage in, garbage out. "low_confidence_warning" flag
isi liye hai: system khud bata deta hai jab usse bharosa na kiya jaaye.
Best result ke liye: seedha upar se photo lo (angle se nahi), achi lighting
(no direct flash glare), aur back panel (plain background, dense text) ka
photo front panel (graphics-heavy) se behtar OCR karta hai.
"""

import cv2
import pytesseract
import numpy as np
from concurrent.futures import ThreadPoolExecutor

MAX_DIMENSION = 3200          # bahut zyada bade phone-photos ko itne tak cap karte hain (speed)
TARGET_DIMENSION = 2200       # OCR ke liye ideal size - isse chote ko upscale karte hain
LOW_CONFIDENCE_THRESHOLD = 35  # iske neeche confidence ho toh warning dikhao


def _correct_orientation(img):
    """
    Tesseract ka OSD (Orientation and Script Detection) use karke check karta
    hai ki image ulti/tirchi toh nahi hai, aur agar hai toh seedha kar deta hai.
    Yeh mobile se li gayi photos mein bahut common issue hai.
    """
    try:
        osd = pytesseract.image_to_osd(img, config="--psm 0")
        rotate_angle = 0
        for line in osd.split("\n"):
            if line.startswith("Rotate:"):
                rotate_angle = int(line.split(":")[1].strip())
                break
        if rotate_angle == 90:
            img = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
        elif rotate_angle == 180:
            img = cv2.rotate(img, cv2.ROTATE_180)
        elif rotate_angle == 270:
            img = cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    except Exception:
        # OSD kabhi kabhi bahut kam text wali image pe fail ho jaata hai -
        # tab bas original orientation ke saath aage badhte hain
        pass
    return img


def _resize_for_ocr(img):
    """
    Image ko OCR ke liye ideal size mein laata hai.
    Tesseract ka accuracy text ki actual pixel-height pe depend karta hai -
    bahut chote text (chahe image resolution kuch bhi ho) ko upscale karna
    padta hai taaki characters clearly bane. Isliye hum "longest side" ko
    ek target size (2200px) ke around laane ki koshish karte hain:
      - Agar image isse chhoti hai -> upscale karo (chhota text bhi padhne layak banega)
      - Agar image bahut badi hai (jaise modern phone camera ki 3000-4000px photo)
        -> ek reasonable cap (3200px) tak hi rakho, warna OCR bahut slow ho jaata hai
           bina accuracy mein khaas fayda diye
    """
    h, w = img.shape[:2]
    longest_side = max(h, w)

    if longest_side > MAX_DIMENSION:
        scale = MAX_DIMENSION / longest_side
    elif longest_side < TARGET_DIMENSION:
        scale = TARGET_DIMENSION / longest_side
    else:
        scale = 1.0

    if scale != 1.0:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

    return img, scale


def _build_variants(gray):
    """
    Grayscale (already-upscaled) image se 2 fast preprocessing variants banata hai.
    Returns list of (variant_name, processed_image)
    """
    variants = []

    # Variant 1: Otsu global threshold - jab lighting roughly uniform ho
    # (studio-lit product photo, plain background). Sabse tez aur zyada
    # cases mein sabse accurate bhi.
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    variants.append(("otsu", otsu))

    # Variant 2: Adaptive threshold - jab photo ke ek hisse mein shadow/glare ho
    # aur doosre mein nahi (real-world hand-held photos mein bahut common) -
    # yeh har chhote region ka apna threshold nikaalta hai, isliye uneven
    # lighting ko Otsu se behtar handle karta hai
    adaptive = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 35, 15
    )
    variants.append(("adaptive", adaptive))

    return variants


def _run_tesseract(processed_img, scale):
    """Ek preprocessed image pe Tesseract chalata hai aur (words, full_text_parts, avg_confidence) return karta hai."""
    custom_config = r'--oem 3 --psm 6'
    data = pytesseract.image_to_data(
        processed_img,
        config=custom_config,
        output_type=pytesseract.Output.DICT
    )

    words = []
    confidences = []
    full_text_parts = []

    n_boxes = len(data['text'])
    for i in range(n_boxes):
        word_text = data['text'][i].strip()
        conf = float(data['conf'][i])

        if word_text == "" or conf < 0:
            continue

        left = int(data['left'][i] / scale)
        top = int(data['top'][i] / scale)
        width = int(data['width'][i] / scale)
        height = int(data['height'][i] / scale)

        words.append({
            "text": word_text,
            "left": left,
            "top": top,
            "width": width,
            "height": height,
            "conf": conf
        })
        confidences.append(conf)
        full_text_parts.append(word_text)

    avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
    return words, full_text_parts, avg_conf


def extract_text_and_boxes(image_path):
    """
    Ek single image process karta hai: load -> orientation fix -> resize ->
    preprocessing variants try -> jiska confidence zyada ho wo pick karo.

    Pehle 2 fast variants (Otsu, Adaptive) try karte hain. Agar dono ka
    confidence kam hai (matlab image mushkil hai - glossy/busy background),
    tabhi ek teesra, thoda slower CLAHE-based variant try karte hain jo
    aise images ke liye specially better kaam karta hai. Isse simple images
    fast rehti hain, aur mushkil images ko extra effort milta hai.

    Returns dict:
    {
        "full_text": "...", "words": [...],
        "image_height": <original height>, "image_width": <original width>,
        "avg_confidence": 82.5, "preprocessing_used": "otsu",
        "low_confidence_warning": False
    }
    """
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"Image load nahi ho payi: {image_path}. Check karo file corrupt toh nahi.")

    original_height, original_width = img.shape[:2]

    img = _correct_orientation(img)
    img, scale = _resize_for_ocr(img)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    variants = _build_variants(gray)

    best_result = None
    best_score = -1
    best_variant_name = None

    for variant_name, processed in variants:
        words, full_text_parts, avg_conf = _run_tesseract(processed, scale)
        score = avg_conf * (1 + min(len(words), 50) / 50)
        if score > best_score:
            best_score = score
            best_result = (words, full_text_parts, avg_conf)
            best_variant_name = variant_name

    # Fast variants dono weak nikle (busy/glossy background jaisa case) -
    # ek zyada powerful (thoda slower) CLAHE variant try karo
    if best_score < LOW_CONFIDENCE_THRESHOLD * 1.3:
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
        _, clahe_otsu = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        words, full_text_parts, avg_conf = _run_tesseract(clahe_otsu, scale)
        score = avg_conf * (1 + min(len(words), 50) / 50)
        if score > best_score:
            best_score = score
            best_result = (words, full_text_parts, avg_conf)
            best_variant_name = "clahe_otsu"

    words, full_text_parts, avg_conf = best_result

    words_out = [
        {**w, "height_ratio": (w["height"] / original_height) if original_height else 0}
        for w in words
    ]

    return {
        "full_text": " ".join(full_text_parts),
        "words": words_out,
        "image_height": original_height,
        "image_width": original_width,
        "avg_confidence": round(avg_conf, 2),
        "preprocessing_used": best_variant_name,
        "low_confidence_warning": avg_conf < LOW_CONFIDENCE_THRESHOLD
    }


def extract_text_and_boxes_multi(image_paths):
    """
    MAIN FUNCTION - isko app.py se call karo jab product ke ek ya zyada
    side-photos upload hui hon (front, back, ingredients list, waghera).

    Saari images PARALLEL mein process hoti hain (ThreadPoolExecutor) taaki
    zyada photos upload karne pe wait time linearly na badhe.

    Returns:
    {
        "images": [ <extract_text_and_boxes() result har image ke liye>, ... ],
        "full_text": "saari images ka text jod kar",
        "avg_confidence": weighted average,
        "any_low_confidence": True agar koi bhi image OCR ke liye mushkil thi
    }
    """
    if not image_paths:
        raise ValueError("Kam se kam ek image chahiye OCR ke liye.")

    # Max 4 threads - itne se zyada parallel Tesseract processes Colab ke
    # limited CPU pe fayda nahi dete, ulta context-switching overhead badhata hai
    with ThreadPoolExecutor(max_workers=min(4, len(image_paths))) as executor:
        per_image_results = list(executor.map(extract_text_and_boxes, image_paths))

    combined_full_text = " \n ".join(r["full_text"] for r in per_image_results)

    all_confidences = [w["conf"] for r in per_image_results for w in r["words"]]
    avg_confidence = round(sum(all_confidences) / len(all_confidences), 2) if all_confidences else 0.0

    return {
        "images": per_image_results,
        "full_text": combined_full_text,
        "avg_confidence": avg_confidence,
        "any_low_confidence": any(r["low_confidence_warning"] for r in per_image_results)
    }
