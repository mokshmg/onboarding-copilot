"""Generate the synthetic Aravali Bank document corpus.

Aravali Bank Limited is FICTIONAL. Every name, number, rate, fee and contact
detail below is invented for a portfolio project. Facts are shared across
documents through the constants at the top, so the corpus stays consistent.

Usage:
    uv run python scripts/generate_corpus.py            # writes data/raw/*.pdf + data/sources.csv
    uv run python scripts/generate_corpus.py --out DIR  # custom output root
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    ListFlowable,
    ListItem,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# --------------------------------------------------------------------------
# Shared facts (single source of truth for every document)
# --------------------------------------------------------------------------
BANK = "Aravali Bank Limited"
SHORT = "Aravali Bank"
CARE_PHONE = "1800-000-4455"
CARE_EMAIL = "care@aravalibank.example"
NODAL_EMAIL = "nodal.officer@aravalibank.example"
PNO_EMAIL = "principal.nodal@aravalibank.example"
DPO_EMAIL = "privacy@aravalibank.example"
EFFECTIVE = "1 October 2026"
EFFECTIVE_ISO = "2026-10-01"

# --------------------------------------------------------------------------
# Fonts (DejaVu has the ₹ glyph). Falls back to common Windows/macOS paths.
# --------------------------------------------------------------------------
FONT_CANDIDATES = [
    (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
    ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
]


def register_fonts() -> None:
    for regular, bold in FONT_CANDIDATES:
        if Path(regular).exists() and Path(bold).exists():
            pdfmetrics.registerFont(TTFont("Body", regular))
            pdfmetrics.registerFont(TTFont("Body-Bold", bold))
            pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold")
            return
    sys.exit("No font with the ₹ glyph found. Install DejaVu Sans or edit FONT_CANDIDATES.")


STYLES: dict[str, ParagraphStyle] = {}


def build_styles() -> None:
    STYLES["title"] = ParagraphStyle(
        "title", fontName="Body-Bold", fontSize=15, leading=19, spaceAfter=4
    )
    STYLES["meta"] = ParagraphStyle(
        "meta",
        fontName="Body",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#555555"),
        spaceAfter=10,
    )
    # Headings are bold at (almost) body size, like many real bank PDFs.
    STYLES["h"] = ParagraphStyle(
        "h", fontName="Body-Bold", fontSize=10.5, leading=14, spaceBefore=10, spaceAfter=4
    )
    STYLES["p"] = ParagraphStyle(
        "p", fontName="Body", fontSize=9.5, leading=13.5, alignment=TA_LEFT, spaceAfter=6
    )
    STYLES["cell"] = ParagraphStyle("cell", fontName="Body", fontSize=8.5, leading=11)
    STYLES["cellb"] = ParagraphStyle("cellb", fontName="Body-Bold", fontSize=8.5, leading=11)
    STYLES["note"] = ParagraphStyle(
        "note",
        fontName="Body",
        fontSize=8,
        leading=10.5,
        textColor=colors.HexColor("#333333"),
        spaceAfter=6,
    )


# --------------------------------------------------------------------------
# Tiny document DSL
#   ("h", text)                      bold heading
#   ("p", text)                      paragraph
#   ("ol", [items])                  numbered list
#   ("ul", [items])                  bulleted list
#   ("table", header, rows, widths)  rows: list of cells, or ("section", label)
#   ("note", text)                   small-print note
# --------------------------------------------------------------------------


def render_table(header: list[str], rows: list, widths: list[float]) -> Table:
    data = [[Paragraph(h, STYLES["cellb"]) for h in header]]
    style = [
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF4")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for row in rows:
        r = len(data)
        if isinstance(row, tuple) and row[0] == "section":
            data.append([Paragraph(row[1], STYLES["cellb"])] + [""] * (len(header) - 1))
            style += [
                ("SPAN", (0, r), (-1, r)),
                ("BACKGROUND", (0, r), (-1, r), colors.HexColor("#F4F4F4")),
            ]
        else:
            data.append([Paragraph(str(c), STYLES["cell"]) for c in row])
    t = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
    t.setStyle(TableStyle(style))
    return t


def render(blocks: list) -> list:
    out = []
    for b in blocks:
        kind = b[0]
        if kind == "h":
            out.append(Paragraph(b[1], STYLES["h"]))
        elif kind == "p":
            out.append(Paragraph(b[1], STYLES["p"]))
        elif kind in ("ol", "ul"):
            items = [ListItem(Paragraph(i, STYLES["p"]), leftIndent=14) for i in b[1]]
            out.append(
                ListFlowable(
                    items,
                    bulletType="1" if kind == "ol" else "bullet",
                    start="1" if kind == "ol" else None,
                    bulletFontName="Body",
                    bulletFontSize=9,
                    leftIndent=14,
                )
            )
        elif kind == "table":
            out.append(render_table(b[1], b[2], b[3]))
            out.append(Spacer(1, 6))
        elif kind == "note":
            out.append(Paragraph(b[1], STYLES["note"]))
    return out


def make_pdf(path: Path, doc: dict) -> None:
    code, version = doc["code"], doc["version"]

    def on_page(canvas, d):
        canvas.saveState()
        canvas.setFont("Body", 7.5)
        canvas.setFillColor(colors.HexColor("#666666"))
        # Repeated header and footer on every page (realistic noise for the cleaner).
        canvas.drawString(18 * mm, A4[1] - 12 * mm, f"{BANK}  |  {doc['header']}")
        canvas.drawRightString(A4[0] - 18 * mm, A4[1] - 12 * mm, f"{code}  |  Version {version}")
        canvas.drawString(18 * mm, 10 * mm, doc["classification"])
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {d.page}")
        canvas.restoreState()

    pdf = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=20 * mm,
        bottomMargin=18 * mm,
        title=doc["title"],
        author=BANK,
        subject="Synthetic document for a portfolio project",
    )
    story = [
        Paragraph(doc["title"], STYLES["title"]),
        Paragraph(
            f"Document code {code} · Version {version} · Effective {doc['effective']} · "
            f"Owner: {doc['owner']} · {doc['classification']}",
            STYLES["meta"],
        ),
        Paragraph(
            "<i>Disclaimer: Aravali Bank is a fictional bank. This document is synthetic "
            "and was created for a software demonstration. It is not financial, legal or "
            "regulatory advice.</i>",
            STYLES["note"],
        ),
    ]
    story += render(doc["blocks"])
    pdf.build(story, onFirstPage=on_page, onLaterPages=on_page)


# ==========================================================================
# DOCUMENT CONTENT
# ==========================================================================

KYC_POLICY = {
    "file": "arb_kyc_cdd_policy.pdf",
    "title": "Know Your Customer (KYC) and Customer Due Diligence Policy",
    "header": "KYC and CDD Policy",
    "code": "ARB-POL-KYC-01",
    "version": "4.2",
    "effective": EFFECTIVE,
    "owner": "Compliance Department",
    "classification": "Public",
    "doc_type": "policy",
    "department": "compliance",
    "access_level": "public",
    "blocks": [
        ("h", "1. Purpose and Scope"),
        (
            "p",
            f'This policy sets out how {BANK} ("the Bank") identifies and verifies its '
            "customers, assesses their risk, and monitors their relationship with the Bank. "
            "It applies to every new and existing customer of savings accounts, current "
            "accounts, credit cards and personal loans, across branch, assisted digital and "
            "fully digital channels. The policy follows the principles of the Prevention of "
            "Money-Laundering Act, 2002 and the KYC directions issued by the Reserve Bank of "
            "India, as interpreted by the Bank's Board-approved KYC framework.",
        ),
        ("h", "2. Key Definitions"),
        (
            "ul",
            [
                "<b>Officially Valid Document (OVD):</b> a document accepted as proof of identity "
                "and address, as listed in Section 4.",
                "<b>Customer Due Diligence (CDD):</b> identifying and verifying the customer and the "
                "beneficial owner, and understanding the purpose of the relationship.",
                "<b>Enhanced Due Diligence (EDD):</b> additional checks applied to high-risk "
                "customers, including source-of-funds verification and senior approval.",
                "<b>Politically Exposed Person (PEP):</b> an individual who is or has been entrusted "
                "with a prominent public function, including heads of state, senior politicians, "
                "senior government or judicial officials, and their close family members.",
                "<b>CKYCR:</b> the Central KYC Records Registry, which stores KYC records and issues "
                "a 14-digit KYC Identifier.",
                "<b>V-CIP (Video KYC):</b> a consent-based, real-time, audio-visual interaction used "
                "to identify a customer remotely.",
            ],
        ),
        ("h", "3. Customer Acceptance"),
        (
            "p",
            "The Bank opens accounts only for customers whose identity can be established. The "
            "Bank will not open an account in an anonymous or fictitious name, or where it "
            "cannot apply appropriate CDD because the customer does not cooperate or provides "
            "unreliable documents. Accounts are not opened for persons whose names appear on "
            "sanctions lists circulated by the Government of India or the United Nations "
            "Security Council.",
        ),
        (
            "p",
            "Eligible applicants for individual products are resident individuals aged 18 "
            "years or above. Minors aged 10 years or above may open and operate a Classic "
            "Savings Account independently with limits described in the Savings Accounts Terms "
            "and Conditions. Non-resident customers are not on-boarded under this policy.",
        ),
        ("h", "4. Documents Accepted for Identity and Address (OVDs)"),
        (
            "p",
            "Every individual customer must submit the Permanent Account Number (PAN) or Form "
            "60, and one of the following OVDs:",
        ),
        (
            "table",
            ["OVD", "Accepted as proof of", "Notes"],
            [
                ["Passport", "Identity and address", "Must be valid on the date of submission"],
                [
                    "Driving licence",
                    "Identity and address",
                    "Must be valid on the date of submission",
                ],
                [
                    "Proof of possession of Aadhaar",
                    "Identity and address",
                    "Aadhaar number must be redacted or masked unless e-KYC authentication is used with "
                    "the customer's consent",
                ],
                [
                    "Voter ID card issued by the Election Commission of India",
                    "Identity and address",
                    "",
                ],
                [
                    "Job card issued by NREGA, signed by a State Government officer",
                    "Identity and address",
                    "",
                ],
                [
                    "Letter issued by the National Population Register with name and address",
                    "Identity and address",
                    "",
                ],
            ],
            [62, 40, 72],
        ),
        (
            "p",
            "<b>Current address different from the OVD:</b> the customer may submit a deemed "
            "OVD for a limited period, such as a utility bill not more than two months old, a "
            "property tax receipt or a pension payment order. The customer must submit an "
            "updated OVD with the current address within three months; otherwise the account "
            "is marked for partial freezing as described in Section 9.",
        ),
        ("h", "5. Modes of Verification"),
        (
            "ol",
            [
                "<b>Branch (in-person):</b> original OVD is verified by an authorised officer, who "
                "records 'original seen and verified' on the copy.",
                "<b>Aadhaar e-KYC (OTP or biometric):</b> used only with the customer's explicit "
                "consent. Accounts opened by OTP-based e-KYC without a face-to-face step are subject "
                "to the limits in Section 5.1.",
                "<b>Video KYC (V-CIP):</b> the full account features are available once V-CIP is "
                "completed successfully.",
                "<b>CKYCR download:</b> if the customer shares a KYC Identifier, the record is "
                "downloaded from CKYCR with consent and the customer is not asked for the same "
                "documents again unless the record is outdated or incomplete.",
            ],
        ),
        ("h", "5.1 Limits on accounts opened through OTP-based e-KYC"),
        (
            "p",
            "An account opened only through OTP-based e-KYC has an aggregate balance limit of "
            "₹1,00,000 and total credits in a financial year of ₹2,00,000. Such an account must "
            "be converted to a fully KYC-compliant account within one year by completing V-CIP "
            "or a branch visit; otherwise no further debits or credits are allowed. Credit cards "
            "and personal loans are not offered on the basis of OTP-based e-KYC alone.",
        ),
        ("h", "5.2 Video KYC requirements"),
        (
            "ul",
            [
                "The session is conducted by a trained official of the Bank located in India, with "
                "live geo-tagging confirming the customer is in India.",
                "The official asks randomised questions to confirm the customer is live and not a "
                "pre-recorded video.",
                "The customer displays the original PAN card; the official captures a clear image "
                "and matches it with the photograph from Aadhaar or the OVD.",
                "The session is recorded and stored securely with a date and time stamp.",
                "Any disruption ends the session; a fresh session must be started.",
                "Every V-CIP account is reviewed by a second official (concurrent audit) before "
                "it is fully activated.",
            ],
        ),
        ("h", "6. Small Accounts"),
        (
            "p",
            "A person without an OVD may open a small account on the basis of a self-attested "
            "photograph and signature or thumb impression, signed in the presence of a Bank "
            "official. A small account has a maximum balance of ₹50,000 at any time, total "
            "credits of ₹1,00,000 in a financial year and total withdrawals and transfers of "
            "₹10,000 in a month. It is valid for 12 months and may be extended by a further "
            "12 months if the customer shows proof of having applied for an OVD. Foreign "
            "remittances cannot be credited to a small account.",
        ),
        ("h", "7. Customer Risk Categorisation"),
        (
            "p",
            "Each customer is placed in a risk category at on-boarding using a scoring model "
            "that considers identity, occupation, nature of business, geography, expected "
            "transaction volume, product and channel. The category is reviewed at least once "
            "every six months for high-risk customers and whenever a trigger event occurs.",
        ),
        (
            "table",
            ["Risk category", "Typical profile", "Due diligence", "Periodic KYC update"],
            [
                [
                    "Low",
                    "Salaried employees with verifiable income, pensioners, government "
                    "employees, students with low expected turnover",
                    "Standard CDD",
                    "Every 10 years",
                ],
                [
                    "Medium",
                    "Self-employed professionals, small traders, customers with cash-heavy "
                    "but explainable activity",
                    "Standard CDD with closer monitoring",
                    "Every 8 years",
                ],
                [
                    "High",
                    "PEPs and their relatives, customers with adverse media, dealers in "
                    "high-value goods, non-face-to-face customers with unusual activity, customers "
                    "from high-risk jurisdictions",
                    "Enhanced Due Diligence",
                    "Every 2 years",
                ],
            ],
            [24, 72, 38, 40],
        ),
        ("h", "8. Enhanced Due Diligence and PEPs"),
        (
            "p",
            "For high-risk customers the Bank verifies the source of funds and source of "
            "wealth, obtains additional documents where needed, and applies closer transaction "
            "monitoring. Establishing a relationship with a PEP, or continuing one when an "
            "existing customer becomes a PEP, requires the approval of the Branch Head and the "
            "Zonal Compliance Officer. Matches against sanctions lists are never cleared by a "
            "system alone: a compliance officer must review and record the decision.",
        ),
        ("h", "9. Periodic Updation (Re-KYC) and Partial Freezing"),
        (
            "p",
            "Customers are reminded at least three times, including once by letter, before "
            "their KYC update falls due. A low-risk customer with no change in KYC information "
            "may confirm this through a self-declaration by email, SMS, internet banking, "
            "mobile banking or at a branch. If KYC is not updated within the due date and a "
            "further grace period of 30 days, the account is partially frozen: credits are "
            "allowed but debits are blocked, except for loan instalments and statutory dues. "
            "The account is unfrozen as soon as KYC is updated.",
        ),
        ("h", "10. Record Keeping and Reporting"),
        (
            "p",
            "Identification records and transaction records are kept for at least five years "
            "after the business relationship ends or the transaction is completed, whichever is "
            "later. Cash transactions above ₹10,00,000 in a month and suspicious transactions are "
            "reported to the Financial Intelligence Unit – India (FIU-IND) within the prescribed "
            "timelines. Customers are never told that a suspicious transaction report has been "
            "filed (no tipping-off).",
        ),
        ("h", "11. Beneficial Ownership"),
        (
            "p",
            "Where a customer acts on behalf of another person, the Bank identifies the "
            "beneficial owner. For companies, a beneficial owner is a natural person who holds "
            "more than 10 per cent of shares or capital, or exercises control through other "
            "means. Individual products covered by this policy may only be held by the natural "
            "person who is the account holder.",
        ),
    ],
}

SCHEDULE = {
    "file": "arb_schedule_of_charges.pdf",
    "title": "Schedule of Service Charges – Retail Banking",
    "header": "Schedule of Charges",
    "code": "ARB-SOC-2026",
    "version": "2026.2",
    "effective": EFFECTIVE,
    "owner": "Retail Products",
    "classification": "Public",
    "doc_type": "schedule_of_charges",
    "department": "retail",
    "access_level": "public",
    "blocks": [
        (
            "p",
            f"The charges below apply from {EFFECTIVE}. All charges are exclusive of Goods "
            "and Services Tax (GST) at 18 per cent unless stated otherwise (see Note 1). "
            "Basic Savings Bank Deposit (BSBD) accounts carry no charges for the basic "
            "services described in the Savings Accounts Terms and Conditions.",
        ),
        ("h", "A. Savings Accounts"),
        (
            "table",
            ["Service", "Basic Savings (BSBD)", "Classic Savings", "Premium Savings"],
            [
                ("section", "Average Monthly Balance (AMB) requirement"),
                ["Metro and urban branches", "Nil", "₹10,000", "₹25,000"],
                ["Semi-urban branches", "Nil", "₹5,000", "₹25,000"],
                ["Rural branches", "Nil", "₹2,500", "₹25,000"],
                ("section", "Charge for not maintaining AMB (per month, see Note 2)"),
                ["Shortfall up to 50% – metro and urban", "Not applicable", "₹200", "₹500"],
                ["Shortfall above 50% – metro and urban", "Not applicable", "₹400", "₹750"],
                ["Shortfall up to 50% – semi-urban", "Not applicable", "₹150", "₹500"],
                ["Shortfall above 50% – semi-urban", "Not applicable", "₹300", "₹750"],
                ["Shortfall up to 50% – rural", "Not applicable", "₹75", "₹500"],
                ["Shortfall above 50% – rural", "Not applicable", "₹150", "₹750"],
                ("section", "Cheque books"),
                ["Free cheque leaves per financial year", "Not issued", "25 leaves", "Unlimited"],
                ["Additional cheque leaves", "Not issued", "₹4 per leaf", "Free"],
                ("section", "Account closure"),
                ["Closed within 14 days of opening", "Free", "Free", "Free"],
                ["Closed after 14 days and within 12 months", "Free", "₹500", "₹500"],
                ["Closed after 12 months", "Free", "Free", "Free"],
                ("section", "Statements and alerts"),
                ["Monthly e-statement", "Free", "Free", "Free"],
                ["Duplicate physical statement (per request)", "₹50", "₹100", "₹100"],
                ["SMS alerts (per quarter)", "Free", "₹15", "Free"],
                ["Stop payment of a cheque (per instrument)", "Not applicable", "₹100", "₹100"],
            ],
            [62, 36, 38, 38],
        ),
        ("h", "B. Debit Cards"),
        (
            "table",
            ["Service", "RuPay Classic", "Visa Classic", "Visa Platinum (Premium only)"],
            [
                ["Issuance fee", "Free", "Free", "Free"],
                [
                    "Annual fee",
                    "Free for BSBD; ₹150 otherwise",
                    "₹250 (first year free)",
                    "₹500, waived if AMB is maintained in all 12 months",
                ],
                ["Replacement of lost or damaged card", "₹200", "₹200", "₹200"],
                ["PIN regeneration at ATM or online", "Free", "Free", "Free"],
                ["Daily ATM withdrawal limit", "₹25,000", "₹50,000", "₹1,00,000"],
                ["Daily purchase limit", "₹50,000", "₹1,00,000", "₹3,00,000"],
            ],
            [50, 38, 38, 48],
        ),
        ("h", "C. ATM Transactions"),
        (
            "table",
            ["Transaction type", "Free transactions per month", "Charge beyond free limit"],
            [
                [
                    "Aravali Bank ATMs (financial and non-financial)",
                    "5",
                    "₹23 per financial; ₹11 per non-financial",
                ],
                [
                    "Other bank ATMs – metro locations",
                    "3",
                    "₹23 per financial; ₹11 per non-financial",
                ],
                [
                    "Other bank ATMs – non-metro locations",
                    "5",
                    "₹23 per financial; ₹11 per non-financial",
                ],
                ["Premium Savings – all ATMs in India", "Unlimited", "Not applicable"],
                [
                    "BSBD – all ATMs",
                    "4 withdrawals in total",
                    "No further withdrawals allowed in that month",
                ],
                ["Declined transaction due to insufficient balance", "–", "₹25"],
            ],
            [70, 44, 60],
        ),
        ("h", "D. Payments and Remittances"),
        (
            "table",
            ["Service", "Internet and mobile banking", "Branch"],
            [
                ["NEFT – up to ₹10,000", "Free", "₹2.50"],
                ["NEFT – above ₹10,000 up to ₹1,00,000", "Free", "₹5"],
                ["NEFT – above ₹1,00,000 up to ₹2,00,000", "Free", "₹15"],
                ["NEFT – above ₹2,00,000", "Free", "₹25"],
                ["RTGS – ₹2,00,000 to ₹5,00,000", "Free", "₹25"],
                ["RTGS – above ₹5,00,000", "Free", "₹50"],
                ["IMPS – up to ₹1,000", "Free", "Not available"],
                ["IMPS – above ₹1,000 up to ₹5,00,000", "Free", "Not available"],
                ["UPI", "Free", "Not applicable"],
                ["Demand draft – up to ₹10,000", "Not available", "₹50"],
                [
                    "Demand draft – above ₹10,000",
                    "Not available",
                    "₹3 per ₹1,000, minimum ₹75, maximum ₹10,000",
                ],
            ],
            [74, 50, 50],
        ),
        ("h", "E. Cheque Returns and Other Charges"),
        (
            "table",
            ["Service", "Charge"],
            [
                [
                    "Cheque issued by customer returned for insufficient funds (inward return)",
                    "₹500 per instance",
                ],
                [
                    "Cheque deposited by customer returned unpaid (outward return)",
                    "₹150 per instance",
                ],
                ["Cheque returned for technical reasons not caused by the customer", "Nil"],
                ["Standing instruction failure due to insufficient funds", "₹200 per instance"],
                ["ECS / NACH debit return", "₹350 per instance"],
                [
                    "Balance certificate or interest certificate",
                    "First free each financial year; ₹100 thereafter",
                ],
                ["Signature verification or photo attestation", "₹100 per request"],
                [
                    "Cash deposit at branch beyond 4 free deposits per month (Classic)",
                    "₹50 per deposit",
                ],
            ],
            [120, 54],
        ),
        ("h", "F. Credit Cards (summary)"),
        (
            "p",
            "Full credit card charges, including finance charges and late payment fees, are "
            "listed in the Credit Cards Product Guide and Most Important Terms and Conditions "
            "(ARB-CC-MITC). Joining fee: Aravali Spark ₹499, Aravali Elite ₹2,999.",
        ),
        ("h", "G. Personal Loans (summary)"),
        (
            "p",
            "Processing fee up to 2 per cent of the loan amount, minimum ₹1,999. Foreclosure "
            "after 12 instalments is charged at 3 per cent of the principal outstanding. "
            "Penal charge for a delayed instalment: 2 per cent per month on the overdue "
            "instalment amount, applied as a charge and not added to the interest rate.",
        ),
        (
            "note",
            "Note 1: GST at 18 per cent applies to all charges except where the service is "
            "exempt under GST law. Note 2: The AMB charge is calculated on the shortfall "
            "for the calendar month. The Bank will not levy any charge that makes the "
            "account balance negative, and will notify the customer by SMS or email when "
            "the balance falls below the required AMB, giving one month to restore it "
            "before the charge applies. Note 3: Charges may be revised with at least 30 "
            "days' notice on the Bank's website and at branches.",
        ),
    ],
}

SAVINGS = {
    "file": "arb_savings_accounts_tnc.pdf",
    "title": "Savings Accounts – Product Guide and Terms and Conditions",
    "header": "Savings Accounts T&C",
    "code": "ARB-SAV-TNC",
    "version": "3.0",
    "effective": EFFECTIVE,
    "owner": "Retail Products",
    "classification": "Public",
    "doc_type": "product_tnc",
    "department": "retail",
    "access_level": "public",
    "blocks": [
        ("h", "1. Account Variants"),
        (
            "table",
            ["Variant", "Who it is for", "AMB requirement", "Key features"],
            [
                [
                    "Basic Savings Bank Deposit (BSBD)",
                    "Any eligible individual who wants a no-frills account",
                    "Nil",
                    "RuPay Classic debit card free; 4 free withdrawals a month "
                    "including ATM; no cheque book",
                ],
                [
                    "Classic Savings",
                    "Salaried and self-employed individuals; minors aged 10 or above",
                    "₹10,000 metro and urban; ₹5,000 semi-urban; ₹2,500 rural",
                    "Visa Classic debit card; 25 free cheque leaves a year",
                ],
                [
                    "Premium Savings",
                    "Customers who keep higher balances",
                    "₹25,000 at all locations",
                    "Visa Platinum debit card; unlimited ATM transactions in India; "
                    "unlimited cheque leaves",
                ],
                [
                    "Senior Citizen Savings",
                    "Resident individuals aged 60 years or above",
                    "₹5,000 at all locations",
                    "Doorstep banking on request; priority service at branches",
                ],
            ],
            [36, 46, 40, 52],
        ),
        ("h", "2. Eligibility"),
        (
            "ul",
            [
                "Resident individuals aged 18 years or above may open any variant.",
                "Minors aged 10 years or above may open a Classic Savings Account in their own name "
                "and operate it independently, with a maximum balance of ₹2,00,000 and a daily "
                "withdrawal limit of ₹10,000. Minors below 10 years may hold an account operated by "
                "a parent or legal guardian.",
                "A customer may hold only one BSBD account with the Bank. A customer who has a BSBD "
                "account cannot hold any other savings account with the Bank; an existing savings "
                "account must be closed within 30 days of opening a BSBD account.",
                "Joint accounts may be opened by up to four resident individuals, with operating "
                "instructions of 'either or survivor', 'former or survivor' or 'jointly'.",
            ],
        ),
        ("h", "3. Documents Required"),
        (
            "p",
            "PAN or Form 60, one OVD and a recent photograph, as described in the KYC and "
            "Customer Due Diligence Policy (ARB-POL-KYC-01). Customers who complete Video KYC "
            "do not need to visit a branch. Customers who use OTP-based Aadhaar e-KYC alone are "
            "subject to a balance limit of ₹1,00,000 until full KYC is completed.",
        ),
        ("h", "4. Interest Rates"),
        (
            "table",
            ["End-of-day balance slab", "Interest rate (per annum)"],
            [
                ["Up to ₹1,00,000", "2.75%"],
                ["Above ₹1,00,000 and up to ₹10,00,000", "3.25%"],
                ["Above ₹10,00,000", "3.50%"],
            ],
            [90, 84],
        ),
        (
            "p",
            "Interest is calculated on the daily closing balance and credited quarterly, at the "
            "end of June, September, December and March. Rates apply to the full balance in "
            "each slab, are the same for all savings variants, and may be changed by the Bank "
            "with notice on its website. Interest earned is subject to tax deduction at source "
            "where applicable under the Income-tax Act.",
        ),
        ("h", "5. Average Monthly Balance and Charges"),
        (
            "p",
            "The Average Monthly Balance is the sum of the closing balances of each day in the "
            "calendar month divided by the number of days in that month. If the AMB falls "
            "below the requirement, the Bank sends an SMS or email alert and allows one month "
            "to restore the balance. If the shortfall continues, the charge in the Schedule of "
            "Service Charges (ARB-SOC-2026) applies. The charge is proportionate to the "
            "shortfall slab and will never make the account balance negative. A customer who "
            "cannot maintain the AMB may ask to convert the account to a BSBD account free of "
            "charge, subject to the BSBD eligibility rules.",
        ),
        ("h", "6. Operating the Account"),
        (
            "ol",
            [
                "Customers can use internet banking, mobile banking, UPI, debit cards, branches and "
                "ATMs. BSBD accounts are limited to 4 withdrawals a month across all channels, "
                "including ATM withdrawals and branch withdrawals.",
                "Cash deposits at a branch are free for the first 4 deposits a month in a Classic "
                "Savings Account; later deposits are charged as per the Schedule of Charges.",
                "An account with no customer-induced transaction for 2 years is classified as "
                "inoperative. It can be reactivated free of charge by updating KYC at any branch or "
                "through Video KYC. Interest continues to be credited to an inoperative account.",
                "Balances unclaimed for 10 years are transferred to the Depositor Education and "
                "Awareness Fund as required by law; the customer can still claim the amount with "
                "interest through the Bank at any time.",
            ],
        ),
        ("h", "7. Nomination"),
        (
            "p",
            "Every account holder is encouraged to register a nominee at account opening. Up to "
            "four nominees may be registered, with the share of each nominee specified in "
            "percentages that add up to 100. A customer who does not wish to nominate must "
            "give a written or digital declaration to that effect.",
        ),
        ("h", "8. Closing the Account"),
        (
            "p",
            "An account may be closed at any branch or through a signed request. Closure within "
            "14 days of opening is free; closure after 14 days and within 12 months is charged "
            "as per the Schedule of Charges; closure after 12 months is free. Unused cheque "
            "leaves and the debit card must be returned or destroyed. The closing balance is "
            "paid by transfer to another account in the customer's name or by demand draft.",
        ),
        ("h", "9. Deposit Insurance"),
        (
            "p",
            "Deposits are insured by the Deposit Insurance and Credit Guarantee Corporation up "
            "to ₹5,00,000 per depositor per bank, for principal and interest together.",
        ),
        ("h", "10. Changes to these Terms"),
        (
            "p",
            "The Bank may change these terms with at least 30 days' notice through its website, "
            "branches and email. A customer who does not accept a change may close the account "
            "within 60 days of the notice without paying any closure charge.",
        ),
    ],
}

CARDS = {
    "file": "arb_credit_cards_mitc.pdf",
    "title": "Credit Cards – Product Guide and Most Important Terms and Conditions",
    "header": "Credit Cards MITC",
    "code": "ARB-CC-MITC",
    "version": "2.1",
    "effective": EFFECTIVE,
    "owner": "Cards Business",
    "classification": "Public",
    "doc_type": "product_tnc",
    "department": "cards",
    "access_level": "public",
    "blocks": [
        ("h", "1. Card Variants"),
        (
            "table",
            ["Feature", "Aravali Spark", "Aravali Elite"],
            [
                ["Joining fee", "₹499", "₹2,999"],
                [
                    "Annual fee (from the second year)",
                    "₹499, waived if annual spends are ₹1,00,000 or more",
                    "₹2,999, waived if annual spends are ₹3,00,000 or more",
                ],
                [
                    "Reward points",
                    "2 points per ₹150 spent",
                    "4 points per ₹150 spent; 10 points per "
                    "₹150 on travel booked through the Aravali portal",
                ],
                ["Airport lounge access", "Not included", "4 domestic visits per quarter"],
                [
                    "Foreign currency markup",
                    "3.5% of the transaction amount",
                    "2.0% of the transaction amount",
                ],
                [
                    "Fuel surcharge waiver",
                    "1% on transactions of ₹400 to ₹4,000, up to ₹250 a month",
                    "1% on transactions of ₹400 to ₹4,000, up to ₹500 a month",
                ],
                ["Add-on cards", "Up to 2, free", "Up to 3, free"],
            ],
            [50, 62, 62],
        ),
        ("h", "2. Eligibility"),
        (
            "table",
            ["Criterion", "Aravali Spark", "Aravali Elite"],
            [
                ("section", "Salaried applicants"),
                ["Age", "21 to 60 years", "21 to 60 years"],
                ["Minimum net monthly income", "₹25,000", "₹1,00,000"],
                [
                    "Minimum employment",
                    "6 months with the current employer",
                    "1 year with the current employer",
                ],
                ("section", "Self-employed applicants"),
                ["Age", "21 to 65 years", "21 to 65 years"],
                ["Minimum annual income (latest ITR)", "₹4,00,000", "₹15,00,000"],
                ["Business vintage", "2 years", "3 years"],
                ("section", "All applicants"),
                ["Minimum credit bureau score", "700", "750"],
                [
                    "Repayment history",
                    "No payment overdue by more than 30 days in the last 12 months",
                    "No payment overdue by more than 30 days in the last 24 months",
                ],
                ["Residency", "Resident Indian", "Resident Indian"],
            ],
            [56, 59, 59],
        ),
        (
            "p",
            "Meeting the eligibility criteria does not guarantee approval. The credit limit is "
            "set by the Bank based on income, existing obligations and credit history. Applicants "
            "with a credit score between 650 and 699 may be considered for Aravali Spark only "
            "against a fixed deposit of at least ₹25,000 (secured card), with the limit set at "
            "90 per cent of the deposit.",
        ),
        ("h", "3. Documents Required"),
        (
            "ul",
            [
                "KYC documents as per the KYC and Customer Due Diligence Policy (PAN is mandatory; "
                "Form 60 is not accepted for credit cards).",
                "Salaried: last 3 months' salary slips and the latest Form 16, or last 3 months' bank "
                "statements showing salary credits.",
                "Self-employed: income tax returns for the last 2 years with computation of income, "
                "and proof of business continuity.",
            ],
        ),
        ("h", "4. Interest and Charges"),
        (
            "table",
            ["Charge", "Aravali Spark", "Aravali Elite"],
            [
                ["Interest-free period", "Up to 50 days", "Up to 50 days"],
                [
                    "Finance charge on revolving balance",
                    "3.6% per month (43.2% per annum)",
                    "3.4% per month (40.8% per annum)",
                ],
                [
                    "Cash advance fee",
                    "2.5% of the amount, minimum ₹500",
                    "2.5% of the amount, minimum ₹500",
                ],
                [
                    "Minimum amount due",
                    "5% of the total outstanding or ₹200, whichever is higher, "
                    "plus any EMI and overdue amounts",
                    "Same as Aravali Spark",
                ],
                [
                    "Over-limit fee (only with the cardholder's consent)",
                    "2.5% of the over-limit amount, minimum ₹550",
                    "2.5% of the over-limit amount, minimum ₹550",
                ],
                ["Card replacement", "₹100", "Free"],
                ["Reward redemption fee", "₹99 per request", "Free"],
            ],
            [56, 59, 59],
        ),
        ("h", "4.1 Late payment fee"),
        (
            "p",
            "Charged when the minimum amount due is not paid by the payment due date. No late "
            "payment fee or finance charge is levied if the amount is paid within 3 days after "
            "the due date; after that, the fee is charged from the due date.",
        ),
        (
            "table",
            ["Total amount due", "Late payment fee"],
            [
                ["Up to ₹500", "Nil"],
                ["₹501 to ₹5,000", "₹500"],
                ["₹5,001 to ₹10,000", "₹750"],
                ["Above ₹10,000", "₹1,200"],
            ],
            [87, 87],
        ),
        ("h", "5. Card Issuance and Activation"),
        (
            "p",
            "A card is issued only after the applicant's explicit consent. The Bank does not "
            "issue unsolicited cards or upgrade a card without written or digital consent. A new "
            "card must be activated within 30 days of issue by generating a PIN or making a "
            "first transaction; if it is not activated, the Bank seeks the customer's consent "
            "by one-time password and, if consent is not given within 7 working days, closes "
            "the card without any charge.",
        ),
        ("h", "6. Closing a Card"),
        (
            "p",
            "A cardholder may close a card at any time through the mobile app, internet "
            "banking, customer care or a written request, provided all dues are cleared. The "
            "Bank closes the card within 7 working days of the request. If the Bank does not "
            "close it within that time, it pays the cardholder ₹500 for each day of delay until "
            "the card is closed.",
        ),
        ("h", "7. Billing Disputes"),
        (
            "p",
            "A cardholder may dispute a transaction within 60 days of the statement date. The "
            "Bank acknowledges the dispute within 2 working days and resolves it within 30 days. "
            "During the investigation, the disputed amount is not counted for the minimum "
            "amount due and no late payment fee is charged on it.",
        ),
        ("h", "8. Grievance Redressal"),
        (
            "p",
            "Complaints may be raised as described in the Grievance Redressal Policy "
            "(ARB-POL-GRV-01), starting with customer care on " + CARE_PHONE + ".",
        ),
    ],
}

PL_POLICY = {
    "file": "arb_personal_loan_credit_policy.pdf",
    "title": "Personal Loan Credit Policy (Internal)",
    "header": "Personal Loan Credit Policy",
    "code": "ARB-CRP-PL-03",
    "version": "3.4",
    "effective": EFFECTIVE,
    "owner": "Retail Credit Risk",
    "classification": "Internal – Restricted to Credit and Operations",
    "doc_type": "credit_policy",
    "department": "credit",
    "access_level": "internal",
    "blocks": [
        ("h", "1. Purpose"),
        (
            "p",
            "This policy defines the eligibility, pricing, underwriting and approval rules for "
            "unsecured personal loans to resident individuals. It is for internal use by credit, "
            "sales and operations staff and must not be shared with customers or third parties.",
        ),
        ("h", "2. Product Parameters"),
        (
            "table",
            ["Parameter", "Value"],
            [
                ["Loan amount", "₹50,000 to ₹25,00,000"],
                ["Tenure", "12 to 60 months"],
                ["Interest type", "Fixed rate for the full tenure"],
                ["Processing fee", "Up to 2% of the loan amount, minimum ₹1,999, plus GST"],
                ["Foreclosure", "Allowed after 12 instalments; 3% of principal outstanding"],
                [
                    "Part-prepayment",
                    "Allowed once a year after 12 instalments, up to 25% of "
                    "principal outstanding, free",
                ],
                [
                    "Cooling-off period",
                    "3 days from disbursement; the borrower may exit by repaying "
                    "principal and proportionate interest without any penalty",
                ],
            ],
            [55, 119],
        ),
        ("h", "3. Eligibility Criteria"),
        (
            "table",
            ["Criterion", "Requirement"],
            [
                ["Age", "21 years at application; not more than 60 years at loan maturity"],
                [
                    "Employment type",
                    "Salaried employees of public sector undertakings, government, "
                    "listed companies and private companies rated Category A or B by the Bank",
                ],
                [
                    "Work experience",
                    "At least 1 year in total and at least 6 months with the current employer",
                ],
                ["Minimum net monthly income", "₹25,000"],
                [
                    "Credit bureau score",
                    "700 or above; applicants with no credit history (score "
                    "'NH' or '-1') need Credit Manager approval",
                ],
                [
                    "Repayment history",
                    "No account overdue by more than 30 days in the last 12 "
                    "months; no write-off or settlement in the last 36 months",
                ],
                ["Residence", "Resident in a city where the Bank has a branch"],
            ],
            [45, 129],
        ),
        ("h", "4. Repayment Capacity (FOIR)"),
        (
            "p",
            "The Fixed Obligation to Income Ratio (FOIR) is the total of all monthly EMIs, "
            "including the proposed loan, divided by net monthly income. The maximum FOIR is 50 "
            "per cent for net monthly income below ₹50,000 and 60 per cent for net monthly "
            "income of ₹50,000 or more. Credit card outstanding is counted at 5 per cent of the "
            "current outstanding balance as a monthly obligation.",
        ),
        (
            "p",
            "The maximum loan amount is the lower of: (a) the amount whose EMI keeps FOIR within "
            "the limit, and (b) 20 times net monthly income for Category A employers or 15 times "
            "net monthly income for Category B employers, subject to the product ceiling of "
            "₹25,00,000.",
        ),
        ("h", "5. Pricing by Risk Grade"),
        (
            "table",
            ["Risk grade", "Credit score", "Interest rate (per annum)", "Processing fee"],
            [
                ["A", "800 and above", "10.75% to 12.00%", "1.0%"],
                ["B", "750 to 799", "12.01% to 14.00%", "1.5%"],
                ["C", "720 to 749", "14.01% to 16.00%", "2.0%"],
                ["D", "700 to 719", "16.01% to 18.00%", "2.0%"],
            ],
            [30, 40, 54, 50],
        ),
        (
            "p",
            "Within each grade, the rate depends on employer category and loan amount. The "
            "Annual Percentage Rate (APR), including all fees, must be shown in the Key Fact "
            "Statement (KFS) given to the borrower before the loan agreement is signed.",
        ),
        ("h", "6. Documents"),
        (
            "ul",
            [
                "KYC as per ARB-POL-KYC-01; PAN is mandatory.",
                "Last 3 months' salary slips.",
                "Last 6 months' bank statements of the salary account (not needed for customers "
                "whose salary is credited to an Aravali Bank account).",
                "Form 16 for the latest financial year.",
                "Employment verification by official email or employer letter.",
            ],
        ),
        ("h", "7. Approval Authority"),
        (
            "table",
            ["Case", "Approver"],
            [
                ["Within policy, up to ₹10,00,000", "Credit Officer"],
                [
                    "Within policy, above ₹10,00,000 up to ₹25,00,000",
                    "Credit Officer and Credit Manager (two approvals)",
                ],
                [
                    "One deviation (for example FOIR up to 5 percentage points above the limit, or "
                    "score 690–699)",
                    "Credit Manager",
                ],
                [
                    "Two or more deviations, or any deviation on a loan above ₹10,00,000",
                    "Head – Retail Credit",
                ],
                [
                    "Applicant is a PEP or a high-risk customer under the KYC policy",
                    "Head – Retail Credit, after Compliance clearance",
                ],
                ["Applicant is a Bank employee or a relative of a director", "Credit Committee"],
            ],
            [110, 64],
        ),
        ("h", "8. Decline Rules and Customer Communication"),
        (
            "p",
            "An application is declined automatically if the score is below 690, if any account "
            "is overdue by more than 90 days, or if the applicant appears on a sanctions or "
            "fraud list. Every decline must be communicated in writing with the main reason in "
            "simple language, and the applicant must be told that they may request a "
            "reconsideration after 90 days. The decision letter must never be sent before a "
            "human credit officer has reviewed the case; automated systems may recommend but "
            "may not issue a final decline.",
        ),
        ("h", "9. Turnaround Time"),
        (
            "p",
            "A credit decision is given within 3 working days of receiving a complete "
            "application. Disbursement is made within 1 working day of signing the agreement and "
            "completing the mandate for EMI collection.",
        ),
    ],
}

OPS_SOP = {
    "file": "arb_onboarding_operations_manual.pdf",
    "title": "Customer Onboarding Operations Manual (Internal)",
    "header": "Onboarding Operations Manual",
    "code": "ARB-OPS-ONB-07",
    "version": "7.1",
    "effective": EFFECTIVE,
    "owner": "Retail Operations",
    "classification": "Internal – Restricted to Operations",
    "doc_type": "operations_manual",
    "department": "operations",
    "access_level": "internal",
    "blocks": [
        ("h", "1. Purpose"),
        (
            "p",
            "This manual describes the standard operating procedure for on-boarding individual "
            "customers for savings accounts, credit cards and personal loans across branch, "
            "assisted digital and fully digital channels. It covers the steps, the checks at "
            "each step, the maker-checker controls, turnaround times and escalation.",
        ),
        ("h", "2. End-to-End Onboarding Steps"),
        (
            "ol",
            [
                "<b>Application capture:</b> collect name, date of birth, mobile number, email, "
                "product selected and channel. Verify the mobile number and email by one-time "
                "password.",
                "<b>Consent:</b> record explicit consent for KYC verification, credit bureau checks "
                "(cards and loans) and data processing, as described in the Privacy Notice. No "
                "verification step may start before consent is recorded.",
                "<b>Identity and address verification:</b> through CKYCR download, Video KYC, "
                "Aadhaar e-KYC with consent, or branch verification of the original OVD.",
                "<b>PAN verification:</b> validate PAN with the Income Tax Department and confirm "
                "that the name and date of birth match the OVD. A name mismatch of more than minor "
                "spelling differences is referred to the checker.",
                "<b>Name screening:</b> screen the applicant against sanctions, PEP, adverse media "
                "and internal fraud lists. Any potential match stops the process until Compliance "
                "clears or confirms it.",
                "<b>Risk categorisation:</b> assign low, medium or high risk using the KYC risk "
                "model.",
                "<b>Product checks:</b> for credit cards and personal loans, pull the credit bureau "
                "report and apply the eligibility rules of the relevant policy.",
                "<b>Maker-checker review:</b> the maker prepares the case; a checker who did not "
                "prepare it reviews and approves or returns it.",
                "<b>Activation and welcome:</b> create the customer ID, open the account or issue "
                "the card, and send the welcome kit and Key Fact Statement where applicable.",
            ],
        ),
        ("h", "3. Cases that Always Need Human Approval"),
        (
            "p",
            "Automated tools, including AI assistants, may collect information, run checks and "
            "recommend decisions, but the following cases must be decided by an authorised "
            "officer and recorded in the case file:",
        ),
        (
            "ul",
            [
                "Any potential match in name screening (sanctions, PEP, adverse media or fraud lists).",
                "Any customer classified as high risk.",
                "Any rejection or decline of an application, before it is communicated to the "
                "customer.",
                "Any deviation from product eligibility rules.",
                "Name or date-of-birth mismatch between PAN and the OVD.",
                "Credit limits above ₹5,00,000 on cards and loan amounts above ₹10,00,000.",
                "Applications where the customer has asked to speak to a person.",
            ],
        ),
        ("h", "4. Turnaround Times (TAT)"),
        (
            "table",
            ["Process", "Standard TAT", "Escalate if pending beyond"],
            [
                [
                    "Savings account opening (complete application)",
                    "2 working days",
                    "3 working days",
                ],
                ["Video KYC scheduling after request", "Same day", "1 working day"],
                ["Credit card decision", "7 working days", "10 working days"],
                ["Personal loan decision", "3 working days", "5 working days"],
                ["Debit card dispatch after account opening", "5 working days", "7 working days"],
                ["Compliance review of a screening match", "2 working days", "3 working days"],
            ],
            [80, 40, 54],
        ),
        ("h", "5. Escalation Matrix"),
        (
            "table",
            ["Level", "Role", "When to escalate"],
            [
                [
                    "L1",
                    "Branch Operations Manager or Digital Onboarding Team Lead",
                    "TAT breach of 1 working day, or customer complaint about delay",
                ],
                [
                    "L2",
                    "Regional Operations Head",
                    "TAT breach of 3 working days, or repeated complaints from the same customer",
                ],
                [
                    "L3",
                    "Head – Retail Operations",
                    "TAT breach of 5 working days, regulatory or media sensitivity",
                ],
            ],
            [16, 70, 88],
        ),
        ("h", "6. Common Reasons for Returning a Case"),
        (
            "ul",
            [
                "Photograph or document image unclear or partially cropped.",
                "OVD expired on the date of submission.",
                "Address on the application does not match the OVD and no deemed OVD is provided.",
                "Signature or consent missing.",
                "Income documents older than 3 months.",
                "Employer not found in the Bank's employer category list (refer to Credit).",
            ],
        ),
        ("h", "7. Handling Customer Data"),
        (
            "p",
            "Staff and systems must collect only the data needed for the product, store "
            "documents only in the approved document management system, and never send Aadhaar "
            "numbers, full account numbers or card numbers by email, chat or SMS. Aadhaar "
            "numbers must be masked to show only the last four digits on any copy retained by "
            "the Bank. Customer data must not be entered into external tools or AI services "
            "that are not approved by Information Security.",
        ),
        ("h", "8. Communication to Customers"),
        (
            "p",
            "Every status change (received, documents pending, under review, approved, declined) "
            "is communicated by SMS and email within 1 working day. A declined customer is told "
            "the main reason in simple language and how to raise a grievance. Staff must never "
            "promise approval, a specific credit limit or an interest rate before the credit "
            "decision is made.",
        ),
    ],
}

GRIEVANCE = {
    "file": "arb_grievance_redressal_policy.pdf",
    "title": "Customer Grievance Redressal Policy",
    "header": "Grievance Redressal Policy",
    "code": "ARB-POL-GRV-01",
    "version": "2.3",
    "effective": EFFECTIVE,
    "owner": "Customer Service",
    "classification": "Public",
    "doc_type": "policy",
    "department": "customer_service",
    "access_level": "public",
    "blocks": [
        ("h", "1. Our Commitment"),
        (
            "p",
            "The Bank aims to resolve every complaint quickly, fairly and free of charge. "
            "Customers are never charged for raising a complaint, and raising a complaint "
            "never affects the services they receive.",
        ),
        ("h", "2. How to Raise a Complaint"),
        (
            "table",
            ["Level", "Contact", "Resolution time"],
            [
                [
                    "Level 1 – Customer Care or Branch",
                    f"Call {CARE_PHONE} (toll-free, 24x7), email "
                    f"{CARE_EMAIL}, the mobile app, or any branch",
                    "7 working days",
                ],
                [
                    "Level 2 – Nodal Officer",
                    f"Email {NODAL_EMAIL} if not resolved at Level 1 or "
                    "not satisfied with the reply",
                    "15 days from receipt at Level 2",
                ],
                [
                    "Level 3 – Principal Nodal Officer",
                    f"Email {PNO_EMAIL} if not satisfied at Level 2",
                    "30 days from the original complaint",
                ],
            ],
            [44, 90, 40],
        ),
        (
            "p",
            "Every complaint receives a reference number by SMS or email within 1 working day. "
            "The customer can track it on the website or the mobile app.",
        ),
        ("h", "3. Escalation to the RBI Ombudsman"),
        (
            "p",
            "If the complaint is not resolved within 30 days of being lodged with the Bank, or "
            "the customer is not satisfied with the Bank's reply, the customer may complain to "
            "the Reserve Bank of India under the Reserve Bank – Integrated Ombudsman Scheme, "
            "2021, through the RBI complaint management system. The complaint to the Ombudsman "
            "must be made within one year of receiving the Bank's reply, or within one year and "
            "30 days of the original complaint if no reply was received.",
        ),
        ("h", "4. Compensation"),
        (
            "table",
            ["Situation", "Compensation"],
            [
                [
                    "Failed ATM withdrawal where the account was debited but cash was not dispensed",
                    "Auto-reversal within 5 calendar days; ₹100 per day of delay beyond that",
                ],
                [
                    "Failed UPI or IMPS transfer where the account was debited but the beneficiary was "
                    "not credited",
                    "Auto-reversal within 1 working day; ₹100 per day of delay beyond that",
                ],
                [
                    "Credit card not closed within 7 working days of a valid request",
                    "₹500 per day of delay until closure",
                ],
                [
                    "Unauthorised electronic transaction reported within 3 working days, where the "
                    "customer was not negligent",
                    "Full amount credited to the account within 10 working days (zero liability)",
                ],
                [
                    "Charge debited in error",
                    "Refund of the charge with interest at the savings rate",
                ],
            ],
            [100, 74],
        ),
        ("h", "5. Unauthorised Electronic Transactions"),
        (
            "p",
            "Customers should report an unauthorised transaction immediately by calling "
            f"{CARE_PHONE}, using the 'Report fraud' option in the mobile app, or replying to "
            "the transaction alert. If the fraud occurred due to a deficiency of the Bank, the "
            "customer's liability is zero regardless of when it is reported. If it was due to "
            "a third-party breach and reported within 3 working days, liability is zero; "
            "reported within 4 to 7 working days, liability is limited to ₹10,000 for "
            "savings accounts and ₹25,000 for credit cards with a limit up to ₹5,00,000. "
            "If the loss was caused by the customer sharing their PIN, password or OTP, the "
            "customer bears the loss until it is reported.",
        ),
        ("h", "6. Review"),
        (
            "p",
            "The Customer Service Committee of the Board reviews complaint trends every quarter "
            "and uses them to improve products and processes. This policy is reviewed every year.",
        ),
    ],
}

PRIVACY = {
    "file": "arb_privacy_notice.pdf",
    "title": "Privacy and Data Protection Notice",
    "header": "Privacy Notice",
    "code": "ARB-PRV-NOT-02",
    "version": "2.0",
    "effective": EFFECTIVE,
    "owner": "Data Protection Office",
    "classification": "Public",
    "doc_type": "policy",
    "department": "compliance",
    "access_level": "public",
    "blocks": [
        ("h", "1. What this Notice Covers"),
        (
            "p",
            "This notice explains what personal data the Bank collects when you apply for or use "
            "its products, why it is collected, who it is shared with, how long it is kept, and "
            "your rights. It is issued in line with the Digital Personal Data Protection Act, "
            "2023 and banking regulations.",
        ),
        ("h", "2. Data We Collect"),
        (
            "ul",
            [
                "Identity and contact data: name, date of birth, gender, photograph, address, mobile "
                "number, email and signature.",
                "KYC data: PAN, OVD details, Aadhaar data where you choose e-KYC (stored masked), "
                "Video KYC recordings and CKYCR identifier.",
                "Financial data: income documents, employment details, bank statements, credit bureau "
                "reports and transaction history.",
                "Device and usage data from the website and mobile app, such as device ID, IP address "
                "and app activity, for security and fraud prevention.",
            ],
        ),
        ("h", "3. Why We Use Your Data"),
        (
            "table",
            ["Purpose", "Basis"],
            [
                [
                    "Verifying your identity and meeting KYC and anti-money-laundering obligations",
                    "Legal obligation",
                ],
                [
                    "Assessing eligibility and credit risk for cards and loans",
                    "Your consent and our contract with you",
                ],
                [
                    "Operating your account, processing transactions and sending alerts",
                    "Contract with you",
                ],
                ["Preventing and investigating fraud", "Legal obligation and legitimate use"],
                [
                    "Sending offers for other products",
                    "Only with your separate consent, which you can withdraw at any time",
                ],
            ],
            [110, 64],
        ),
        ("h", "4. Who We Share Data With"),
        (
            "p",
            "The Bank shares data only as needed with: the Central KYC Records Registry; credit "
            "information companies; payment networks and card schemes; regulators, tax "
            "authorities and law enforcement agencies when required by law; and service "
            "providers that work for the Bank under contracts requiring confidentiality and "
            "security. The Bank does not sell personal data.",
        ),
        ("h", "5. Automated Processing and AI"),
        (
            "p",
            "The Bank may use automated systems, including AI assistants, to read documents, "
            "answer questions and recommend decisions. A final decision to decline an "
            "application, close an account or report a customer is always taken or reviewed by "
            "an authorised employee. You can ask for a human review of any automated "
            "recommendation that affects you.",
        ),
        ("h", "6. Retention"),
        (
            "p",
            "KYC and transaction records are kept for at least 5 years after the relationship "
            "ends, as required by anti-money-laundering law. Applications that are declined or "
            "withdrawn are kept for 2 years and then deleted, unless a law requires longer "
            "retention. Video KYC recordings are kept for the same period as KYC records.",
        ),
        ("h", "7. Your Rights"),
        (
            "ul",
            [
                "Access a summary of your personal data and how it is used.",
                "Correct inaccurate or incomplete data.",
                "Withdraw consent for purposes based on consent; this does not affect processing "
                "required by law or processing already done.",
                "Ask for erasure of data that is no longer needed, subject to retention laws.",
                "Nominate a person to exercise your rights in case of death or incapacity.",
                "Raise a grievance with the Bank's Data Protection Officer and, if not satisfied, "
                "with the Data Protection Board of India.",
            ],
        ),
        ("h", "8. Contact"),
        (
            "p",
            f"Data Protection Officer, {BANK}: {DPO_EMAIL}. Requests are acknowledged within 2 "
            "working days and answered within 30 days.",
        ),
    ],
}

DOCUMENTS = [KYC_POLICY, SCHEDULE, SAVINGS, CARDS, PL_POLICY, OPS_SOP, GRIEVANCE, PRIVACY]


def write_manifest(path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "filename",
                "title",
                "doc_code",
                "publisher",
                "doc_type",
                "department",
                "access_level",
                "version",
                "effective_date",
                "source",
            ]
        )
        for d in DOCUMENTS:
            w.writerow(
                [
                    d["file"],
                    d["title"],
                    d["code"],
                    BANK,
                    d["doc_type"],
                    d["department"],
                    d["access_level"],
                    d["version"],
                    EFFECTIVE_ISO,
                    "synthetic (scripts/generate_corpus.py)",
                ]
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=".", help="Project root (default: current directory)")
    args = parser.parse_args()
    root = Path(args.out)
    raw = root / "data" / "raw"
    raw.mkdir(parents=True, exist_ok=True)

    register_fonts()
    build_styles()
    for d in DOCUMENTS:
        make_pdf(raw / d["file"], d)
        print(f"wrote {raw / d['file']}")
    write_manifest(root / "data" / "sources.csv")
    print(f"wrote {root / 'data' / 'sources.csv'} ({len(DOCUMENTS)} documents)")


if __name__ == "__main__":
    main()
