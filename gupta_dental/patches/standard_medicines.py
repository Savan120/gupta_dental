import frappe

from gupta_dental.api.catalog import ensure_medicines, medicine_key

MEDICINES = (
    "Paracetamol 500 mg",
    "Paracetamol 650 mg",
    "Diclofenac 50 mg + Paracetamol 325 mg",
    "Aceclofenac 100 mg + Serratiopeptidase 15 mg + Paracetamol 325 mg",
    "Aceclofenac 100 mg + Paracetamol 325 mg",
    "Amoxicillin 500 mg",
    "Amoxicillin + Clavulanic acid 625 mg",
    "Metronidazole 400 mg",
    "Cefixime 200 mg",
    "Doxycycline 100 mg",
    "Pantoprazole 40 mg",
    "Rabeprazole 20 mg",
    "Fluconazole 150 mg",
    "Clotrimazole 1% oral preparation",
    "Nystatin oral suspension",
    "Miconazole oral gel",
    "Chlorhexidine 0.2%",
    "Chlorhexidine 0.12%",
    "Povidone iodine gargle",
    "Benzydamine 0.15%",
    "Triamcinolone acetonide 0.1% oral paste",
    "Lignocaine 2% oral gel",
    "Choline salicylate oral gel",
    "Benzocaine 20% gel",
    "Acyclovir 5% cream",
    "Gelatin sponge",
    "Ibuprofen + Paracetamol suspension (5 ml)",
    "Amoxicillin suspension",
    "Amoxicillin + Clavulanate suspension 228.5 mg (5 ml)",
    "Amoxicillin + Clavulanate suspension 375 mg (5 ml)",
    "Metronidazole suspension 200 mg (5 ml)",
)


def execute():
    existing = {medicine_key(name) for name in frappe.get_all("Item", pluck="item_name") if name}
    ensure_medicines([name for name in MEDICINES if medicine_key(name) not in existing])
