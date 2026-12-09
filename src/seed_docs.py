"""Generate the bundled multi-page PDF handbook for Document RAG & benchmarking.

Creates `data/company_handbook.pdf` (8 distinct, clearly structured pages covering
QuickBite Restaurant Group policies, SLAs, loyalty rules, food safety, suppliers,
employee benefits, and support/privacy compliance).

Usage:
    python -m src.seed_docs
"""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

from src.database import DB_DIR

HANDBOOK_PDF_FILE = DB_DIR / "company_handbook.pdf"

HANDBOOK_PAGES: list[dict[str, object]] = [
    {
        "title": "Section 1: Executive Overview & 2026 Strategic KPIs",
        "paragraphs": [
            "QuickBite Restaurant Group operates fast-casual restaurants across major US metropolitan regions, focused on high-speed service, freshly prepared menu items, and transparent sourcing.",
            "Expansion Goal: QuickBite plans to expand from 12 active locations to 25 locations nationwide by the end of 2027, prioritizing high-density commuter corridors with drive-thru capability.",
            "Financial Targets for 2026: Company-wide gross margin target is 62%, and store-level operating margin target is 18%. Average order value (AOV) target is $16.50 across all channels.",
            "Digital Adoption: The Mobile App ordering channel is targeted to reach 40% of total order volume by Q4 2026, supported by targeted push promotions and loyalty perks.",
            "Sustainability Pledge: QuickBite is committed to transitioning 100% of customer-facing packaging to certified compostable materials by Q4 2026 and reducing store food waste by 20% year-over-year.",
        ],
    },
    {
        "title": "Section 2: Customer Refund & Compensation Policy",
        "paragraphs": [
            "Refund Eligibility Window: Customers may request a full or partial refund within 48 hours of the original order timestamp by providing their order number or registered email address.",
            "Delivery Delay Compensation: Any Delivery order arriving more than 45 minutes past the promised delivery window automatically qualifies for a $10 digital apology voucher credited to the customer's account.",
            "Missing or Incorrect Items: Frontline agents may issue an immediate item-level refund or remake without escalation for claims up to $74.99. Any single refund of $75 or more requires Store Manager or Support Lead approval.",
            "Non-Refundable Items: Redeemed free promotional items, expired gift cards where permitted by law, and orders cancelled after kitchen preparation has already started are non-refundable.",
            "Processing Timeline: Approved card refunds are transmitted immediately and typically appear on the customer's bank statement within 3 to 5 business days. Loyalty points spent on a refunded order are restored within 24 hours.",
        ],
    },
    {
        "title": "Section 3: Loyalty Rewards Program Rules",
        "paragraphs": [
            "QuickBite Rewards is a four-tier loyalty program designed to reward repeat guests across In-Store, Drive-Thru, Mobile App, and Delivery purchases.",
            "Tier Thresholds and Earn Rates: Bronze tier (0 to 499 points) earns 1.0 point per $1 spent. Silver tier (500 to 1,499 points) earns a 1.25x points multiplier plus a free birthday side item. Gold tier (1,500 to 3,999 points) earns a 1.5x points multiplier plus access to the priority drive-thru pickup lane. Platinum tier (4,000 or more points) earns a 2.0x points multiplier, one free monthly combo meal, and waived delivery fees on all Mobile App orders.",
            "Point Redemption: Every 250 points may be redeemed for $5 off an eligible order. Points cannot be exchanged for cash or transferred between separate customer accounts.",
            "Expiration Rule: Accumulated reward points expire automatically after 12 consecutive months of zero qualifying account activity. Members receive an email reminder 30 days prior to expiration.",
        ],
    },
    {
        "title": "Section 4: Store Operations & Drive-Thru SLA",
        "paragraphs": [
            "Drive-Thru Speed Standard: Every drive-thru store must maintain an average order preparation time under 180 seconds (3 minutes) from order confirmation to window handoff.",
            "Peak-Hour Staffing Minimum: During the weekday lunch peak from 11:30 AM to 1:30 PM, every location must schedule a minimum of 6 active crew members including at least one Shift Lead or Store Manager.",
            "Sanitization & Holding Standards: All food-contact surfaces must undergo a full sanitization cycle every 2 hours. Fried menu items such as French fries and onion rings have a strict maximum holding time of 15 minutes before discard.",
            "Cold Storage Compliance: Walk-in coolers and prep refrigerators must remain strictly between 34 degrees Fahrenheit and 38 degrees Fahrenheit, with automated temperature logs checked three times per day.",
        ],
    },
    {
        "title": "Section 5: Food Safety, Allergens & Nutrition Standards",
        "paragraphs": [
            "Allergen Disclosure: QuickBite tracks six primary allergens across every recipe: gluten, dairy, soy, peanuts, sesame, and eggs. Updated allergen matrices must be posted at every counter and inside the Mobile App.",
            "Vegetarian Preparation Policy: Vegetarian items such as the Veggie Garden Burger and fries are prepared using dedicated fryers and separate grill zones to prevent cross-contact with meat proteins.",
            "Nutrition & Sodium Cap: By the end of 2026, all standard entrees must comply with a maximum sodium cap of 950 mg per serving without sacrificing flavor quality.",
            "Oil Quality & Certification: Kitchen leads must test frying oil daily; oil must be replaced immediately if Total Polar Materials (TPM) reach or exceed 24%. All Shift Leads and Store Managers must complete ServSafe Manager certification within 30 days of hire or promotion.",
        ],
    },
    {
        "title": "Section 6: Supplier Sourcing & Inventory Guidelines",
        "paragraphs": [
            "Preferred Supplier Reliability: To remain on QuickBite's Preferred Supplier List, vendors must maintain a minimum reliability score of 4.2 out of 5.0. Suppliers falling below 4.2 are placed on a 60-day corrective action plan.",
            "Safety Stock & Reorder Policy: Every store must maintain a safety stock buffer equal to 3 days of average ingredient consumption. Whenever on-hand stock drops below the configured reorder_level_kg threshold, the store manager triggers an emergency replenishment order within 4 hours.",
            "Local Sourcing Commitment: QuickBite aims to source at least 35% of fresh produce from regional farms located within 150 miles of each metropolitan hub.",
            "Supplier Quality Audits: The Supply Chain Quality team conducts mandatory quarterly on-site audits covering cold-chain transport integrity, traceability records, and packaging sustainability compliance.",
        ],
    },
    {
        "title": "Section 7: Employee Benefits, Scheduling & Training",
        "paragraphs": [
            "Predictable Scheduling: Store Managers must publish crew shift schedules at least 14 days in advance. Any employer-initiated schedule change with fewer than 48 hours notice earns a $25 predictability bonus.",
            "Full-Time Eligibility & Healthcare: Employees averaging 32 or more hours per week qualify for full-time status, including medical, dental, and vision insurance coverage starting on the first day of the month after 60 days of service.",
            "Tuition Reimbursement: Eligible employees with at least 6 months of tenure may claim up to $3,500 per calendar year in tuition reimbursement for accredited college or culinary programs.",
            "Meal Discounts & PTO: Team members receive a 50% meal discount while on shift and a 25% discount when dining off-duty. Full-time employees accrue 10 days of Paid Time Off (PTO) during Year 1 and 15 days of PTO starting in Year 3.",
        ],
    },
    {
        "title": "Section 8: Data Privacy, Security & Support Escalation SLA",
        "paragraphs": [
            "Support Ticket Resolution SLAs: Customer support tickets must be resolved within strict priority targets - Urgent tickets in under 2 hours, High priority tickets in under 6 hours, Medium priority tickets in under 24 hours, and Low priority tickets in under 48 hours.",
            "Escalation Protocol: Any Urgent ticket unresolved after 60 minutes is automatically paged to the on-call Operations Director. Billing disputes involving suspected card fraud are routed directly to the Risk & Compliance desk.",
            "Customer Data Privacy: Personally identifiable information (PII) is retained for a maximum of 36 months following a customer's most recent order, after which records are anonymized unless legal hold applies.",
            "Incident Notification & PCI Compliance: All in-store and mobile payment processors must maintain annual PCI-DSS Level 1 compliance. Any suspected customer data breach must be reported to the Data Protection Officer within 72 hours of discovery.",
        ],
    },
]


def seed_handbook_pdf(pdf_path: Path | str | None = None) -> Path:
    """Create the multi-page QuickBite Operations & Policy Handbook PDF."""
    target_pdf = Path(pdf_path) if pdf_path is not None else HANDBOOK_PDF_FILE
    target_pdf.parent.mkdir(parents=True, exist_ok=True)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=False)

    for page_num, section in enumerate(HANDBOOK_PAGES, start=1):
        pdf.add_page()
        # Header banner
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(90, 90, 90)
        pdf.cell(
            0,
            8,
            "QuickBite Restaurant Group - Operations & Policy Handbook (2026)",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.ln(3)

        # Section title
        pdf.set_font("Helvetica", "B", 16)
        pdf.set_text_color(20, 40, 80)
        pdf.multi_cell(0, 9, str(section["title"]))
        pdf.ln(4)

        # Body paragraphs
        pdf.set_font("Helvetica", "", 11)
        pdf.set_text_color(30, 30, 30)
        for paragraph in section["paragraphs"]:
            pdf.multi_cell(0, 6.5, str(paragraph))
            pdf.ln(4)

        # Footer with page number
        pdf.set_y(-18)
        pdf.set_font("Helvetica", "I", 9)
        pdf.set_text_color(120, 120, 120)
        pdf.cell(0, 8, f"Page {page_num} of {len(HANDBOOK_PAGES)}", align="C")

    pdf.output(str(target_pdf))
    return target_pdf


if __name__ == "__main__":
    out = seed_handbook_pdf()
    print(f"Generated {len(HANDBOOK_PAGES)}-page PDF handbook at '{out}'")
