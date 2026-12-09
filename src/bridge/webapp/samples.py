"""Synthetic ORU^R01 samples for the web console.

Every value is invented. The third sample is invalid on purpose (missing OBX-6
unit) so the UI can show a typed rejection without any real data.
"""

from __future__ import annotations

SAMPLE_MESSAGES: list[dict[str, str]] = [
    {
        "id": "basic",
        "label": "Basic panel - 2 observations",
        "description": "Haemoglobin and leukocytes, both final. One high flag.",
        "message": (
            "MSH|^~\\&|LIS|NORTHVALE|EMR|NORTHVALE|20260115083000||ORU^R01|MSG0001|P|2.5.1\n"
            "PID|1||SYN000123^^^NORTHVALE^MR||DOE^JANE^^^||19800101|F\n"
            "OBR|1|ORD001|FIL001|718-7^Hemoglobin [Mass/volume] in Blood^LN|||20260115080000\n"
            "OBX|1|NM|718-7^Hemoglobin^LN||13.5|g/dL|12.0-16.0|N|||F\n"
            "OBX|2|NM|6690-2^Leukocytes^LN||11.8|10*3/uL|4.0-11.0|H|||F"
        ),
    },
    {
        "id": "abnormal",
        "label": "Metabolic panel - critical flags",
        "description": "Potassium high, sodium and glucose low. Shows H/L badges.",
        "message": (
            "MSH|^~\\&|LIS|NORTHVALE|EMR|NORTHVALE|20260116091500||ORU^R01|MSG0042|P|2.5.1\n"
            "PID|1||SYN000456^^^NORTHVALE^MR||KHAN^SAM^^^||19920304|M\n"
            "OBR|1|ORD042|FIL042|24323-8^Comprehensive metabolic 2000 panel^LN|||20260116090000\n"
            "OBX|1|NM|2823-3^Potassium [Moles/volume] in Serum or Plasma^LN||6.4|mmol/L|3.5-5.1|H|||F\n"
            "OBX|2|NM|2951-2^Sodium [Moles/volume] in Serum or Plasma^LN||128|mmol/L|135-145|L|||F\n"
            "OBX|3|NM|2345-7^Glucose [Mass/volume] in Serum or Plasma^LN||42|mg/dL|70-99|L|||F"
        ),
    },
    {
        "id": "rejected",
        "label": "Rejected - missing OBX-6 unit",
        "description": "Numeric observation without a UCUM unit. Convert to see the error state.",
        "message": (
            "MSH|^~\\&|LIS|NORTHVALE|EMR|NORTHVALE|20260117103000||ORU^R01|MSG0107|P|2.5.1\n"
            "PID|1||SYN000789^^^NORTHVALE^MR||PATEL^RIA^^^||19750612|F\n"
            "OBR|1|ORD107|FIL107|58410-2^CBC panel^LN|||20260117102000\n"
            "OBX|1|NM|718-7^Hemoglobin^LN||9.8||12.0-16.0|L|||F"
        ),
    },
]
