# -*- coding: utf-8 -*-
import sys, io
# Force UTF-8 output on Windows
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

"""
=======================================================================
  WIDA AI Solutions Engineer - Horizon B2B Request Processor
  مساعد ذكي لمعالجة طلبات عملاء شركة هورايزون
=======================================================================

Architecture:
  1. DATA EXTRACTION  → استخراج البيانات الأساسية من نص الطلب
  2. CLASSIFICATION   → تصنيف الطلب بالخدمة المناسبة من الكتالوج
  3. POLICY CHECK     → فحص السياسات التشغيلية (سجل، موعد، نطاق...)
  4. OUTPUT GENERATE  → توليد الملخص الداخلي الموحد (14 حقل)
  5. DATA STORE       → حفظ النتائج في ملفات + CSV مجمّع

Author: AI Solutions Engineer Candidate
Date:   2026-08-23
"""

import os
import csv
import json
import re
from datetime import datetime
from pathlib import Path

# ──────────────────────────────────────────────────────────────────────────────
# SECTION 1: KNOWLEDGE BASE (Service Catalog + Operating Policies)
# ──────────────────────────────────────────────────────────────────────────────

SERVICE_CATALOG = {
    1: {
        "name": "الاستشارات الإدارية والتحول التشغيلي",
        "keywords": [
            "مراجع", "توحيد", "إجراء", "تشغيلي", "هيكل", "دور", "مؤشر", "أداء",
            "مسودة", "عملية", "تحسين", "إعادة تصميم", "اعتماد", "كفاءة", "تنظيم",
            "خطوات", "سياسة", "آلية", "توثيق"
        ],
        "excludes": ["نظام", "تطبيق", "برمجة", "تطوير تطبيق", "محاسب", "قانون"],
        "min_days": 10,
        "max_days": 15,
    },
    2: {
        "name": "أتمتة العمليات والحلول الذكية",
        "keywords": [
            "آلي", "أتمتة", "مسار", "تلقائي", "بريد", "استخراج",
            "ذكاء اصطناعي", "مساعد ذكي", "معالجة", "يقرأ", "يرسل",
            "ربط", "workflow", "بيانات"
        ],
        "excludes": ["تطبيق جوال", "واجهة مستخدم كاملة"],
        "min_days": 5,
        "max_days": 10,
    },
    3: {
        "name": "تطوير البرمجيات والأنظمة المخصصة",
        "keywords": [
            "تطوير", "برمجة", "تطبيق جوال", "موقع", "منصة", "نظام جديد",
            "واجهة", "بناء نظام", "كود"
        ],
        "excludes": ["صيانة فقط", "تسويق", "دعم فقط"],
        "min_days": 15,
        "max_days": 30,
    },
    4: {
        "name": "البنية التحتية السحابية والأمن السيبراني",
        "keywords": [
            "سحابي", "cloud", "استضافة", "نسخ احتياطي", "حماية", "أمن",
            "خادم", "بيئة تقنية", "تقييم أمني"
        ],
        "excludes": ["شهادة امتثال قانونية", "تدقيق رسمي"],
        "min_days": 5,
        "max_days": 7,
    },
    5: {
        "name": "تحليل البيانات ولوحات ذكاء الأعمال",
        "keywords": [
            "لوحة", "مؤشر", "تحليل بيانات", "تقرير", "excel", "ملفات",
            "إكسل", "مبيعات", "dashboard", "BI", "قيمة", "مرتجع",
            "أسبوعي", "شهري", "نموذج بيانات"
        ],
        "excludes": ["تطبيق تشغيلي كامل", "إصلاح محاسبي"],
        "min_days": 4,
        "max_days": 8,
    },
    6: {
        "name": "التدريب وبناء القدرات الرقمية",
        "keywords": [
            "تدريب", "ورشة", "تأهيل", "نقل معرفة", "برنامج تدريبي",
            "موظفين", "مهارات رقمية"
        ],
        "excludes": ["تنفيذ مشروع", "اعتماد رسمي"],
        "min_days": 3,
        "max_days": 5,
    },
    7: {
        "name": "التكامل والربط بين الأنظمة",
        "keywords": [
            "ERP", "CRM", "API", "ربط نظام", "تكامل", "مزامنة", "نقل بيانات",
            "موصل", "واجهة برمجية", "integration"
        ],
        "excludes": ["استبدال النظام", "تطوير النظام المصدري"],
        "min_days": 5,
        "max_days": 12,
    },
    8: {
        "name": "الدعم الفني والصيانة التشغيلية",
        "keywords": [
            "صيانة", "دعم فني", "عطل", "إصلاح", "تحسينات محدودة",
            "نظام قائم", "دعم"
        ],
        "excludes": ["إعادة بناء", "منتج جديد كامل"],
        "min_days": 0,
        "max_days": 999,  # حسب اتفاقية مستوى الخدمة
    },
}

# الخدمات التي تتعارض مع الطلب إذا طابقت
OUT_OF_SCOPE_KEYWORDS = [
    "تسويق", "إعلانات", "مؤثرين", "حملة تسويقية", "سوشيال ميديا",
    "محتوى يومي", "تواصل اجتماعي", "marketing", "influencer",
    "محاسبة", "قانوني", "امتثال قانوني", "شهادة قانونية"
]

# ──────────────────────────────────────────────────────────────────────────────
# SECTION 2: DATA EXTRACTION ENGINE
# ──────────────────────────────────────────────────────────────────────────────

def extract_field(text: str, keys: list[str]) -> str:
    """استخراج قيمة حقل من نص باستخدام قائمة مفاتيح بحث."""
    lines = text.splitlines()
    for line in lines:
        for key in keys:
            if key in line and ":" in line:
                value = line.split(":", 1)[-1].strip()
                if value and value not in ["غير مذكور", "غير مرفق", "غير محددة", "غير محدد", "غير محددة"]:
                    return value
                elif value:
                    return f"غير مذكور [{value}]"
    return "غير مذكور"

def extract_days(text: str) -> int | None:
    """استخراج عدد أيام العمل من النص."""
    patterns = [
        r'خلال\s+(\d+)\s+يوم',
        r'(\d+)\s+يوم\s+عمل',
        r'(\d+)\s+أيام\s+عمل',
        r'(\d+)\s+يوم',
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return int(match.group(1))

    # مواعيد مبهمة
    if any(w in text for w in ["قريب", "عاجل", "سريع", "قريبًا"]):
        return -1  # رمز للموعد المبهم
    return None

def extract_request_data(text: str) -> dict:
    """استخراج كل البيانات الأساسية من نص الطلب."""
    data = {}

    # اسم الجهة
    data["entity"] = extract_field(text, ["الجهة", "من", "اسم الشركة"])
    if "غير مذكور" in data["entity"]:
        data["entity"] = "غير محددة"

    # شخص التواصل
    data["contact_person"] = extract_field(text, ["شخص التواصل", "المسؤول", "التواصل"])
    if "غير مذكور" in data["contact_person"]:
        # محاولة استخراج الاسم من السطر الذي يحتوي على "ليان" مثلاً
        lines = text.splitlines()
        for line in lines:
            if "شخص التواصل" in line:
                val = line.split(":", 1)[-1].strip()
                data["contact_person"] = val if val else "غير مذكور"
                break

    # وسيلة التواصل
    contact_line = extract_field(text, ["وسيلة التواصل", "البريد", "الهاتف"])
    data["contact_method"] = contact_line

    # الاحتياج
    need_lines = []
    in_need = False
    lines = text.splitlines()
    for line in lines:
        stripped = line.strip()
        if any(k in stripped for k in ["الاحتياج:", "نص الطلب:", "المطلوب:"]):
            in_need = True
            val = stripped.split(":", 1)[-1].strip()
            if val:
                need_lines.append(val)
        elif in_need:
            if stripped and not any(
                k in stripped for k in ["الموعد المطلوب", "السجل التجاري", "شخص التواصل", "وسيلة التواصل"]
            ):
                need_lines.append(stripped)
            else:
                break
    data["need"] = " ".join(need_lines).strip() if need_lines else "غير مذكور"

    # الموعد
    data["deadline_text"] = extract_field(text, ["الموعد المطلوب", "الموعد", "المدة"])
    data["deadline_days"] = extract_days(text)

    # السجل التجاري
    cr_line = extract_field(text, ["السجل التجاري", "سجل"])
    if "غير مرفق" in cr_line or "غير مذكور" in cr_line:
        data["commercial_register"] = "غير متوفر"
    elif "غير مذكور [غير مذكور]" in cr_line:
        data["commercial_register"] = "غير واضح"
    elif any(w in text for w in ["سجل افتراضي", "سجل رقم", "9900"]):
        # استخراج رقم السجل
        cr_match = re.search(r'سجل افتراضي رقم\s+([\d]+)', text)
        if cr_match:
            data["commercial_register"] = f"متوفر (رقم: {cr_match.group(1)})"
        else:
            data["commercial_register"] = "متوفر"
    elif cr_line != "غير مذكور":
        data["commercial_register"] = f"متوفر ({cr_line})"
    else:
        data["commercial_register"] = "غير واضح"

    return data

# ──────────────────────────────────────────────────────────────────────────────
# SECTION 3: CLASSIFICATION ENGINE
# ──────────────────────────────────────────────────────────────────────────────

def score_service(text: str, service: dict) -> int:
    """احسب نقاط مطابقة نص الطلب مع خدمة معينة."""
    score = 0
    text_lower = text.lower()
    for kw in service["keywords"]:
        if kw in text or kw in text_lower:
            score += 1
    # خصم نقاط للاستثناءات
    for ex in service.get("excludes", []):
        if ex in text:
            score -= 2
    return score

def classify_request(text: str) -> tuple[dict | None, dict | None, bool]:
    """
    تصنيف الطلب.
    Returns: (primary_service, secondary_service, is_out_of_scope)
    """
    # فحص ما إذا كان الطلب خارج النطاق أصلاً
    out_of_scope_count = sum(1 for kw in OUT_OF_SCOPE_KEYWORDS if kw in text)
    if out_of_scope_count >= 2:
        return None, None, True

    # احسب نقاط كل خدمة
    scores = {}
    for svc_id, svc in SERVICE_CATALOG.items():
        s = score_service(text, svc)
        if s > 0:
            scores[svc_id] = s

    if not scores:
        # لا يوجد تصنيف واضح
        return None, None, False

    # ترتيب تنازلي
    sorted_svcs = sorted(scores.items(), key=lambda x: x[1], reverse=True)

    primary_id = sorted_svcs[0][0]
    primary = {"id": primary_id, **SERVICE_CATALOG[primary_id]}

    secondary = None
    if len(sorted_svcs) >= 2 and sorted_svcs[1][1] >= 2:
        sec_id = sorted_svcs[1][0]
        secondary = {"id": sec_id, **SERVICE_CATALOG[sec_id]}

    return primary, secondary, False

# ──────────────────────────────────────────────────────────────────────────────
# SECTION 4: POLICY ENFORCEMENT ENGINE
# ──────────────────────────────────────────────────────────────────────────────

def check_policies(data: dict, primary_service: dict | None, is_out_of_scope: bool) -> dict:
    """
    فحص جميع السياسات التشغيلية الـ 8.
    Returns: dict مع status وtنبيهات وخطوة تالية.
    """
    alerts = []
    missing_data = []
    policy_status = "متوافق"
    next_step = "تحويل للعمليات للمراجعة والمتابعة."

    # --- البيانات الأساسية ---
    if data["entity"] == "غير محددة":
        missing_data.append("اسم الجهة")
    if "غير مذكور" in data["contact_person"] or not data["contact_person"]:
        missing_data.append("اسم شخص التواصل وصفته")
    if "غير مذكور" in data["contact_method"] or not data["contact_method"]:
        missing_data.append("وسيلة تواصل")
    if not data["need"] or data["need"] == "غير مذكور" or len(data["need"]) < 15:
        missing_data.append("وصف الاحتياج (غير واضح أو مبهم)")
    if data["deadline_text"] in ["غير مذكور", "غير محدد", ""] or data["deadline_days"] == -1:
        missing_data.append("الموعد المطلوب (مبهم أو غير محدد)")

    # --- السجل التجاري (سياسة 1) ---
    if "غير متوفر" in data["commercial_register"]:
        alerts.append("⚠️ السجل التجاري غير مرفق — يمكن التحليل والتصنيف لكن لا يحول للتنفيذ.")
        if policy_status == "متوافق":
            policy_status = "بيانات ناقصة — لا يحول للتنفيذ"

    # --- خارج النطاق (سياسة 5) ---
    if is_out_of_scope:
        alerts.append("❌ الطلب خارج نطاق خدمات هورايزون — يُحال للمبيعات لاستيضاح أو إحالة.")
        policy_status = "خارج النطاق"
        next_step = "إحالة للمبيعات — الطلب لا يطابق أي خدمة موثقة في الكتالوج."
        return {
            "status": policy_status,
            "alerts": alerts,
            "missing": missing_data,
            "next_step": next_step,
        }

    # --- طلب مبهم بالكامل (بيانات غير كافية) ---
    if not primary_service and len(missing_data) >= 3:
        alerts.append("❌ بيانات غير كافية لتصنيف الطلب — مبهم جداً.")
        policy_status = "بيانات غير كافية للتصنيف"
        next_step = "إحالة للمبيعات لاستيضاح الاحتياج الفعلي قبل أي تصنيف."
        return {
            "status": policy_status,
            "alerts": alerts,
            "missing": missing_data,
            "next_step": next_step,
        }

    # --- فحص الموعد (سياسات 2 و3) ---
    if primary_service and data["deadline_days"] is not None and data["deadline_days"] != -1:
        days = data["deadline_days"]

        # سياسة 2: أقل من 3 أيام
        if days < 3:
            alerts.append(f"🚫 POLICY VIOLATION: الموعد المطلوب {days} أيام < الحد الأدنى المسموح (3 أيام). يجب إيقاف الطلب.")
            policy_status = "مخالف — الموعد أقل من الحد الأدنى"
            next_step = "إيقاف الطلب وإشعار العميل بأن الحد الأدنى 3 أيام عمل."

        # سياسة 3: أقل من القياسي لكن >= 3
        elif days < primary_service["min_days"]:
            alerts.append(
                f"⚡ طلب عاجل: الموعد المطلوب {days} أيام < الزمن القياسي "
                f"({primary_service['min_days']}-{primary_service['max_days']} يوم). "
                "يتطلب موافقة مدير العمليات وتسعير استعجال."
            )
            policy_status = "عاجل — يتطلب موافقة مدير العمليات وتسعير استعجال"
            next_step = "تصعيد لمدير العمليات للموافقة + تسعير استعجال قبل الالتزام."

        # الموعد ضمن النطاق القياسي
        elif days <= primary_service["max_days"]:
            alerts.append(f"✅ الموعد {days} أيام ضمن الزمن القياسي للخدمة ({primary_service['min_days']}-{primary_service['max_days']} يوم).")

        # الموعد أكبر من القياسي (مريح جداً)
        else:
            alerts.append(f"✅ الموعد {days} أيام يتجاوز الزمن القياسي — وقت كافٍ.")

    # --- فحص اكتمال البيانات (سياسة 4) ---
    if missing_data:
        alerts.append(f"📋 بيانات ناقصة: {', '.join(missing_data)}.")
        if policy_status == "متوافق":
            policy_status = "بيانات ناقصة — تحتاج استيضاح"
            next_step = "التواصل مع العميل لاستكمال البيانات الناقصة قبل الاعتماد."

    # --- سياسة 7: لا تسعير أو عمل مجاني ---
    if any(w in data.get("need", "") for w in ["مجاني", "بدون تكلفة", "مجانًا", "مجانا"]):
        alerts.append("💰 الطلب يتضمن إشارة لعمل مجاني أو تكلفة محدودة — يُحال للمبيعات للاعتماد التجاري.")
        if policy_status == "متوافق":
            policy_status = "يتطلب اعتماد تجاري"
            next_step = "إحالة للمبيعات — الطلب يذكر تكلفة أو مجانية تحتاج اعتماداً تجارياً."

    return {
        "status": policy_status,
        "alerts": alerts,
        "missing": missing_data,
        "next_step": next_step,
    }

# ──────────────────────────────────────────────────────────────────────────────
# SECTION 5: OUTPUT GENERATOR (Template-Based)
# ──────────────────────────────────────────────────────────────────────────────

def generate_output(
    request_id: str,
    raw_text: str,
    data: dict,
    primary: dict | None,
    secondary: dict | None,
    policy: dict,
    is_out_of_scope: bool,
) -> str:
    """توليد الملخص الداخلي الموحد حسب النموذج المحدد."""

    # الخدمة الأساسية
    if primary:
        primary_str = f"{primary['id']} - {primary['name']}"
    elif is_out_of_scope:
        primary_str = "خارج النطاق"
    else:
        primary_str = "غير محدد (بيانات غير كافية)"

    # الخدمة الثانوية
    if secondary:
        secondary_str = f"{secondary['id']} - {secondary['name']}"
    else:
        secondary_str = "لا توجد"

    # البيانات الناقصة
    missing_str = "، ".join(policy["missing"]) if policy["missing"] else "لا توجد"

    # التنبيهات
    alerts_str = "\n                 ".join(policy["alerts"]) if policy["alerts"] else "لا توجد"

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    output = f"""
╔══════════════════════════════════════════════════════════════════════════╗
║              [ملخص معالجة طلب عميل] – Horizon B2B Services             ║
║              طلب رقم: {request_id:<8}  |  تاريخ المعالجة: {timestamp}      ║
╚══════════════════════════════════════════════════════════════════════════╝

- اسم الجهة:                {data['entity']}
- شخص التواصل وصفته:        {data['contact_person']}
- وسيلة التواصل:            {data['contact_method']}
- ملخص الاحتياج:            {data['need']}
- الخدمة الأساسية المقترحة: {primary_str}
- الخدمة الثانوية إن وجدت: {secondary_str}
- السجل التجاري:            {data['commercial_register']}
- الموعد المطلوب:           {data['deadline_text']}
- تقييم السياسات:           {policy['status']}
- البيانات الناقصة:         {missing_str}
- التنبيهات المهمة:         {alerts_str}
- الخطوة التالية المقترحة:  {policy['next_step']}
- حالة المراجعة البشرية:    ⏳ بانتظار المراجعة

══════════════════════════════════════════════════════════════════════════
  تنبيه: هذا الملخص صادر عن نظام معالجة تلقائي. يجب مراجعة موظف مخوّل
  للتحقق من التصنيف والتنبيهات قبل إرسال أي التزام للعميل.
══════════════════════════════════════════════════════════════════════════
"""
    return output.strip()

# ──────────────────────────────────────────────────────────────────────────────
# SECTION 6: MAIN PROCESSOR PIPELINE
# ──────────────────────────────────────────────────────────────────────────────

def process_request(request_id: str, text: str) -> dict:
    """
    الـ Pipeline الرئيسي:
    Input  → Extract → Classify → PolicyCheck → Output
    """
    print(f"\n{'='*70}")
    print(f"  🔄 معالجة الطلب: {request_id}")
    print(f"{'='*70}")

    # Step 1: Data Extraction
    print("  📥 Step 1: استخراج البيانات...")
    data = extract_request_data(text)

    # Step 2: Classification
    print("  🏷️  Step 2: تصنيف الطلب...")
    primary, secondary, is_out_of_scope = classify_request(text)

    if is_out_of_scope:
        print("     → خارج النطاق")
    elif primary:
        print(f"     → الخدمة الأساسية: {primary['id']} - {primary['name']}")
        if secondary:
            print(f"     → الخدمة الثانوية: {secondary['id']} - {secondary['name']}")
    else:
        print("     → غير محدد (بيانات غير كافية)")

    # Step 3: Policy Check
    print("  📋 Step 3: فحص السياسات...")
    policy = check_policies(data, primary, is_out_of_scope)
    print(f"     → الحالة: {policy['status']}")

    # Step 4: Generate Output
    print("  📄 Step 4: توليد الملخص...")
    output_text = generate_output(request_id, text, data, primary, secondary, policy, is_out_of_scope)

    result = {
        "request_id": request_id,
        "entity": data["entity"],
        "contact_person": data["contact_person"],
        "contact_method": data["contact_method"],
        "need_summary": data["need"][:80] + "..." if len(data["need"]) > 80 else data["need"],
        "primary_service": f"{primary['id']} - {primary['name']}" if primary else ("خارج النطاق" if is_out_of_scope else "غير محدد"),
        "secondary_service": f"{secondary['id']} - {secondary['name']}" if secondary else "لا توجد",
        "commercial_register": data["commercial_register"],
        "deadline": data["deadline_text"],
        "policy_status": policy["status"],
        "missing_data": " | ".join(policy["missing"]) if policy["missing"] else "لا توجد",
        "alerts_count": len(policy["alerts"]),
        "next_step": policy["next_step"],
        "human_review_status": "بانتظار المراجعة",
        "processed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "output_text": output_text,
    }

    return result

# ──────────────────────────────────────────────────────────────────────────────
# SECTION 7: FILE I/O & DATA STORE
# ──────────────────────────────────────────────────────────────────────────────

def load_request_files(package_dir: str) -> dict[str, str]:
    """تحميل ملفات الطلبات من مجلد Package_Files."""
    requests = {}
    package_path = Path(package_dir)

    # تحميل جميع ملفات الطلبات التي تحتوي على كلمة Request
    request_files = sorted([f for f in package_path.glob("*.txt") if "Request" in f.name])
    for f in request_files:
        parts = f.stem.split("_")
        request_id = parts[-1] if len(parts) > 1 else f.stem
        with open(f, encoding="utf-8") as fp:
            requests[request_id] = fp.read()
        print(f"  ✅ تم تحميل: {f.name}")

    return requests

def save_output(result: dict, output_dir: Path) -> str:
    """حفظ ملخص الطلب في ملف نصي."""
    output_file = output_dir / f"Request_{result['request_id']}_Summary.txt"
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(result["output_text"])
    return str(output_file)

def save_csv_log(results: list[dict], output_dir: Path) -> str:
    """حفظ سجل مجمّع لجميع الطلبات في ملف CSV."""
    csv_file = output_dir / "all_requests_log.csv"

    fieldnames = [
        "request_id", "entity", "contact_person", "contact_method",
        "need_summary", "primary_service", "secondary_service",
        "commercial_register", "deadline", "policy_status",
        "missing_data", "alerts_count", "next_step",
        "human_review_status", "processed_at",
    ]

    with open(csv_file, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            row = {k: r[k] for k in fieldnames}
            writer.writerow(row)

    return str(csv_file)

def save_json_log(results: list[dict], output_dir: Path) -> str:
    """حفظ سجل JSON كامل لجميع الطلبات."""
    json_file = output_dir / "all_requests_log.json"
    export = []
    for r in results:
        item = {k: v for k, v in r.items() if k != "output_text"}
        export.append(item)

    with open(json_file, "w", encoding="utf-8") as f:
        json.dump(export, f, ensure_ascii=False, indent=2)

    return str(json_file)

# ──────────────────────────────────────────────────────────────────────────────
# SECTION 8: ENTRY POINT
# ──────────────────────────────────────────────────────────────────────────────

def main():
    print("""
=======================================================================
  WIDA AI Request Processor - Horizon B2B Services
  مساعد ذكي لمعالجة طلبات العملاء
=======================================================================
    """)

    # --- تحديد المسارات ---
    base_dir = Path(__file__).parent
    package_dir = base_dir / "Package_Files"
    output_dir = base_dir / "outputs"
    output_dir.mkdir(exist_ok=True)

    # --- تحميل الطلبات ---
    print("📂 تحميل ملفات الطلبات...")
    requests = load_request_files(str(package_dir))

    if not requests:
        print("❌ لم يتم العثور على ملفات طلبات! تحقق من مجلد Package_Files.")
        return

    print(f"  ✅ تم تحميل {len(requests)} طلب.\n")

    # --- معالجة كل طلب ---
    all_results = []
    for req_id, req_text in sorted(requests.items()):
        result = process_request(req_id, req_text)
        all_results.append(result)

        # حفظ الملخص الفردي
        out_path = save_output(result, output_dir)
        print(f"  💾 تم الحفظ: {out_path}")

    # --- حفظ السجل المجمّع ---
    print(f"\n{'='*70}")
    print("  📊 حفظ السجلات المجمّعة...")
    csv_path = save_csv_log(all_results, output_dir)
    json_path = save_json_log(all_results, output_dir)
    print(f"  📋 CSV : {csv_path}")
    print(f"  📋 JSON: {json_path}")

    # --- الملخص النهائي ---
    print("\n" + "="*70)
    print("  >> اكتملت المعالجة! ملخص النتائج:")
    print("="*70)
    print(f"  {'الطلب':<8} {'الخدمة':<40} {'الحالة'}")
    print("  " + "-"*75)
    for r in all_results:
        svc = r["primary_service"][:38] if len(r["primary_service"]) > 38 else r["primary_service"]
        status = r["policy_status"][:30] if len(r["policy_status"]) > 30 else r["policy_status"]
        print(f"  {r['request_id']:<8} {svc:<40} {status}")

    print(f"\n  >> المخرجات في: {output_dir}")
    print("="*70 + "\n")


if __name__ == "__main__":
    main()
