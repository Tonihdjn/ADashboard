"""Generate SOP-06 PDF: Product Returns and Refunds."""
import fitz

FONT = "helv"
FONT_BOLD = "hebo"

SOP_06 = {
    "title": "SOP: Product Returns and Refunds",
    "sections": [
        ("1. Purpose",
         "Establish a clear, consistent process for accepting product returns and issuing refunds "
         "to protect customers' rights, minimise loss, and prevent fraud."),
        ("2. Scope",
         "Applies to all staff handling transactions at the counter, by phone, or via online channels."),
        ("3. Return Eligibility",
         "A product is eligible for return if ALL of the following conditions are met:\n"
         "- The return is requested within 7 calendar days of the purchase date.\n"
         "- The original receipt or invoice number is provided.\n"
         "- The product is in its original, unused condition with packaging intact.\n"
         "- The reason falls into an accepted category: manufacturing defect, wrong item fulfilled, "
         "or significant mismatch from the product description.\n"
         "Products that are NOT eligible for return: consumables once opened, items sold under a "
         "final-sale or clearance label, and custom/special-order items."),
        ("4. Initiating a Return",
         "- The customer presents the item and receipt to any staff member.\n"
         "- Staff checks eligibility against Section 3 before accepting the return.\n"
         "- If eligible, fill in the Return Form (physical or digital) with: date, customer name, "
         "invoice number, product name, quantity, reason code, and condition assessment.\n"
         "- Attach a photo of the returned item before placing it in the return holding area."),
        ("5. Approval Authority",
         "- Refunds or exchanges up to IDR 150,000: front-line staff may approve independently.\n"
         "- Refunds or exchanges IDR 150,001 – IDR 500,000: Supervisor or Shift Leader approval required.\n"
         "- Refunds above IDR 500,000 or any return dispute: Store Manager approval required. "
         "Manager must be informed even if not physically present."),
        ("6. Refund Methods",
         "- Cash refunds are available for original cash purchases only, up to IDR 500,000; "
         "amounts above require Manager sign-off and are disbursed from the safe, not the till.\n"
         "- Purchases made by card or transfer are refunded to the original payment instrument; "
         "process timeline follows the payment provider (typically 3–7 business days).\n"
         "- Store credit (voucher) may be offered as an alternative and must be accepted only with "
         "the customer's explicit agreement — never as a default without asking."),
        ("7. Exchange",
         "- An exchange for the same item (replacement) is the preferred resolution for defective goods.\n"
         "- An exchange for a different item of equal or lesser value follows the same approval thresholds "
         "as a refund. If the replacement item is higher in value, the customer pays the difference."),
        ("8. Disputed Returns",
         "- If a customer disputes a rejection, do not argue at the counter. Calmly note the dispute "
         "and immediately refer the matter to the Manager.\n"
         "- The Manager's decision is final at store level. If the customer wishes to escalate further, "
         "provide the head-office contact in writing."),
        ("9. Returned Stock Handling",
         "- Items confirmed defective are tagged 'DEFECTIVE' and quarantined for supplier return or write-off.\n"
         "- Items in resaleable condition are re-tagged and returned to the shelf within 24 hours.\n"
         "- All returned items are recorded in the inventory system on the same day."),
        ("10. Record Keeping",
         "Return Forms are filed (digital or physical) and retained for a minimum of one year. "
         "The Manager reviews return data monthly to identify product quality or fulfilment patterns."),
    ]
}


def build_pdf(sop: dict, out_path: str):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    margin_left = 50
    y = 60

    page.insert_text((margin_left, y), sop["title"], fontname=FONT_BOLD, fontsize=14)
    y += 20
    page.insert_text((margin_left, y), "Internal document | Version 1.0 | Effective: 1 January 2026",
                     fontname=FONT, fontsize=9)
    y += 28

    for heading, body in sop["sections"]:
        page.insert_text((margin_left, y), heading, fontname=FONT_BOLD, fontsize=11)
        y += 16

        for raw_line in body.split("\n"):
            words = raw_line.split()
            current = ""
            indent = 8 if raw_line.startswith("-") else 0
            for word in words:
                test = (current + " " + word).strip()
                if len(test) > 95:
                    page.insert_text((margin_left + indent, y), current, fontname=FONT, fontsize=10)
                    y += 14
                    if y > 790:
                        page = doc.new_page(width=595, height=842)
                        y = 60
                    current = word
                else:
                    current = test
            if current:
                page.insert_text((margin_left + indent, y), current, fontname=FONT, fontsize=10)
                y += 14
                if y > 790:
                    page = doc.new_page(width=595, height=842)
                    y = 60

        y += 10
        if y > 790:
            page = doc.new_page(width=595, height=842)
            y = 60

    doc.save(out_path)
    doc.close()
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    build_pdf(SOP_06, "data/toko/SOP-06_Product_Returns_and_Refunds.pdf")
