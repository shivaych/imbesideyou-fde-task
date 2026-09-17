"""Process catalogues: how a segment's evidence maps to a stable label.

Dataset A: process code == (portal, page).  Dataset B: the same three portals and
five page templates are reused for *different* work; the real process is named by
the case-id prefix (P2..P13, read from the L2 row-click name) and by the note text
the worker types.  P1 (expense settlement) shares hr/payroll-items with P4 (payroll
change) and its rows carry no id, so it is the default for that page.

Label strings are our own (README: only consistency is evaluated) — they are chosen to
be human-readable for the Step 2 analysis.
"""
from __future__ import annotations

import re

# ---- Dataset A ---------------------------------------------------------------
A_CODE_OF = {}
for _i, _portal in enumerate(("hr", "fin", "ops")):
    for _j, _page in enumerate(("resident-tax", "payroll-items", "leave-applications",
                                "social-insurance", "onboarding")):
        A_CODE_OF[(_portal, _page)] = "ABCDEFGHIJKLMNO"[_i * 5 + _j]

A_NAME = {
    "A": "resident_tax_notice_check", "B": "payroll_remarks_deductions", "C": "childcare_leave_check",
    "D": "social_insurance_correction", "E": "new_hire_verification", "F": "invoice_approval",
    "G": "expense_claim_approval", "H": "bank_reconciliation", "I": "budget_variance_analysis",
    "J": "payment_processing", "K": "order_processing", "L": "inventory_adjustment",
    "M": "supplier_contact", "N": "shipment_tracking", "O": "returns_processing",
}

# ---- Dataset B ---------------------------------------------------------------
# prefix -> (label, Japanese name, portal, page, note-text marker)
B_PROCESS = {
    "P1":  ("hr_expense_settlement",        "経費精算",        "hr",  "payroll-items",      "経費精算確認"),
    "P2":  ("hr_attendance_leave_approval", "勤怠・休暇申請",   "hr",  "leave-applications", "勤怠申請確認"),
    "P3":  ("hr_new_hire_verification",     "入社手続き",      "hr",  "onboarding",         "入社照合完了"),
    "P4":  ("hr_payroll_change",            "給与変更",        "hr",  "payroll-items",      "給与変更登録"),
    "P5":  ("hr_benefits_application",      "福利厚生申請",    "hr",  "social-insurance",   "福利厚生申請処理完了"),
    "P6":  ("fin_invoice_approval",         "請求書承認",      "fin", "payroll-items",      "請求書照合完了"),
    "P7":  ("fin_payment_processing",       "支払処理",        "fin", "onboarding",         "支払処理確認"),
    "P8":  ("fin_budget_variance_analysis", "予算差異分析",    "fin", "social-insurance",   "予算差異分析完了"),
    "P9":  ("fin_manager_expense_approval", "経費承認（管理職）", "fin", "leave-applications", "経費承認（管理職）"),
    "P10": ("fin_purchase_order_mgmt",      "発注管理",        "fin", "resident-tax",       "発注管理処理"),
    "P11": ("ops_inventory_management",     "在庫管理",        "ops", "payroll-items",      "在庫調整登録"),
    "P12": ("ops_contract_management",      "契約管理",        "ops", "leave-applications", "契約管理処理"),
    "P13": ("ops_it_request",               "IT申請",          "ops", "social-insurance",   "IT申請処理完了"),
}
B_DEFAULT_OF_PAGE = {}   # (portal, page) -> prefix when no id / note evidence
for _p, (_lab, _jp, _portal, _page, _marker) in B_PROCESS.items():
    B_DEFAULT_OF_PAGE.setdefault((_portal, _page), _p)   # P1 wins over P4 on hr/payroll-items

_PREFIX_RE = re.compile(r"^(P\d{1,2})-\d{6,}-\d{3}$")


def b_prefix_of_case(case_id: str | None) -> str | None:
    if not case_id:
        return None
    m = _PREFIX_RE.match(case_id)
    return m.group(1) if m else None


def b_prefix_of_note(text: str | None) -> str | None:
    if not text:
        return None
    for p, (_l, _j, _po, _pa, marker) in B_PROCESS.items():
        if marker in text:
            return p
    return None


# hr/payroll-items is shared by P1 (expense settlement) and P4 (payroll change); the OK
# button there always carries a P4 batch id, so the row that was clicked decides.
B_ROW_VOCAB = {
    "P1": {"出張旅費", "消耗品費", "研修費", "交通費精算", "接待交際費"},
    "P4": {"昇給", "扶養控除変更", "役職手当新設", "残業手当調整", "役職手当廃止", "住宅手当変更"},
}


def b_prefix_of_row(text: str | None) -> str | None:
    if not text:
        return None
    t = text.strip()
    for p, words in B_ROW_VOCAB.items():
        if t in words:
            return p
    return None


def b_label(prefix: str | None, portal: str | None, page: str | None) -> str:
    if prefix in B_PROCESS:
        return B_PROCESS[prefix][0]
    p = B_DEFAULT_OF_PAGE.get((portal, page))
    if p:
        return B_PROCESS[p][0]
    return f"unknown_{portal or 'na'}_{page or 'na'}"
