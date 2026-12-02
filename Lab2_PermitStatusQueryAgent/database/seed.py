"""Create and fill the permits database with FICTIONAL sample data.

Run with:  python -m database.seed

Repeatable: every row has a fixed permit_id and is inserted with INSERT OR IGNORE,
so running this script many times never creates duplicates.

All data is in 2026 so that "June" has one clear meaning (2026-06-01 to 2026-06-30).
"""
from database.db import get_write_connection, init_db

# (applicant_name, permit_type, application_date, status, county, description)
# permit_id is generated from the position in this list: PRM-2026-0001, 0002, ...
PERMITS = [
    # --- January - May ---
    ("Brightwater Homes LLC", "Building", "2026-01-12", "Approved", "Maple County", "New two-story single-family home, 2,400 sq ft"),
    ("Dana Whitfield", "Electrical", "2026-01-20", "Approved", "Cedar County", "Replace 100A electrical panel with 200A service"),
    ("Orchard Lane Plumbing Co", "Plumbing", "2026-02-03", "Approved", "Maple County", "Replace water heater and supply lines"),
    ("Marcus Delgado", "Roofing", "2026-02-10", "Approved", "Riverton County", "Tear-off and re-roof, asphalt shingles"),
    ("Ironbridge Developments", "Building", "2026-02-18", "Rejected", "Harlan County", "Four-unit apartment addition, setback violation"),
    ("Priya Natarajan", "Mechanical", "2026-02-25", "Approved", "Maple County", "Install central air conditioning unit"),
    ("Fernhill Bakery Inc", "Electrical", "2026-03-04", "Approved", "Riverton County", "Commercial kitchen wiring upgrade"),
    ("Tom Haverford-Lund", "Demolition", "2026-03-11", "Approved", "Cedar County", "Demolish detached garage"),
    ("Silverpine Estates", "Building", "2026-03-19", "Approved", "Harlan County", "Community clubhouse renovation"),
    ("Aisha Okonkwo", "Plumbing", "2026-03-27", "Rejected", "Maple County", "Bathroom relocation, incomplete drawings"),
    ("Gable & Sons Roofing", "Roofing", "2026-04-02", "Approved", "Cedar County", "Metal roof installation on barn"),
    ("Liam Brannigan", "Electrical", "2026-04-09", "Rejected", "Harlan County", "Detached workshop wiring, missing load calculation"),
    ("Cobalt Ridge Builders", "Building", "2026-04-15", "Approved", "Riverton County", "Single-story medical office, 5,000 sq ft"),
    ("Nora Villanueva", "Mechanical", "2026-04-22", "Approved", "Cedar County", "Furnace replacement"),
    ("Harbor Point Hotel Group", "Plumbing", "2026-04-29", "Approved", "Maple County", "Backflow preventer installation"),
    ("Elliot Granger", "Building", "2026-05-06", "Approved", "Harlan County", "Deck addition, 300 sq ft"),
    ("Westfield Electric Supply", "Electrical", "2026-05-13", "Approved", "Maple County", "Rooftop solar array interconnection"),
    ("Yuki Tanaka-Reyes", "Demolition", "2026-05-20", "Rejected", "Riverton County", "Partial demolition of historic storefront"),
    ("Pinecrest Plumbing", "Plumbing", "2026-05-28", "Approved", "Cedar County", "Sewer line repair"),
    # --- June (dense, for date-based questions) ---
    ("Sunrise Dental Partners", "Electrical", "2026-06-01", "Pending", "Maple County", "Add dedicated circuits for new dental equipment"),
    ("Robert Castellanos", "Building", "2026-06-02", "Under Review", "Cedar County", "Garage conversion to accessory dwelling unit"),
    ("Meadowlark Farms", "Electrical", "2026-06-04", "Pending", "Riverton County", "Irrigation pump three-phase power"),
    ("Hannah Pemberton", "Plumbing", "2026-06-05", "Approved", "Maple County", "Kitchen remodel plumbing rough-in"),
    ("Quartz Hill Construction", "Building", "2026-06-08", "Pending", "Harlan County", "Retail strip mall, 12,000 sq ft"),
    ("Giovanni Ricci", "Electrical", "2026-06-09", "Approved", "Cedar County", "EV charger installation in residential garage"),
    ("Lakeshore Fitness LLC", "Mechanical", "2026-06-11", "Under Review", "Maple County", "Rooftop HVAC units for gym"),
    ("Samantha Oyelaran", "Roofing", "2026-06-12", "Pending", "Riverton County", "Roof replacement after storm damage"),
    ("Redwood Dental Arts", "Electrical", "2026-06-15", "Pending", "Harlan County", "Tenant improvement lighting and outlets"),
    ("Daniel Kowalczyk", "Plumbing", "2026-06-16", "Approved", "Harlan County", "Install fire sprinkler line to basement"),
    ("Evergreen Schools District", "Building", "2026-06-18", "Under Review", "Cedar County", "Gymnasium roof structural reinforcement"),
    ("Tessa Montgomery", "Electrical", "2026-06-19", "Under Review", "Maple County", "Backup generator transfer switch"),
    ("Blue Heron Marina", "Plumbing", "2026-06-22", "Pending", "Riverton County", "Dockside fuel and water line installation"),
    ("Victor Amadi", "Electrical", "2026-06-24", "Rejected", "Cedar County", "Unpermitted subpanel, plans not stamped"),
    ("Northgate Storage Co", "Demolition", "2026-06-25", "Approved", "Harlan County", "Remove obsolete storage sheds"),
    ("Imani Fairweather", "Mechanical", "2026-06-26", "Pending", "Maple County", "Heat pump installation"),
    ("Cedar Ridge Church", "Electrical", "2026-06-29", "Pending", "Cedar County", "Sanctuary lighting and sound system wiring"),
    ("Oscar Lindqvist", "Building", "2026-06-30", "Approved", "Riverton County", "Screened porch addition"),
    # --- July - November ---
    ("Pelican Bay Resort", "Plumbing", "2026-07-07", "Approved", "Maple County", "Pool plumbing and drainage upgrade"),
    ("Leah Rosenthal", "Electrical", "2026-07-14", "Approved", "Riverton County", "Whole-house rewire, 1950s home"),
    ("Granite Peak Builders", "Building", "2026-07-21", "Under Review", "Harlan County", "Three-story office building shell"),
    ("Kenji Watanabe", "Roofing", "2026-07-29", "Approved", "Cedar County", "Skylight installation and reroof"),
    ("Amber Valley Dairy", "Electrical", "2026-08-05", "Pending", "Harlan County", "Milking parlor electrical upgrade"),
    ("Carlos Beaumont", "Plumbing", "2026-08-12", "Rejected", "Cedar County", "Septic tank replacement, failed soil test"),
    ("Summit Auto Group", "Building", "2026-08-19", "Approved", "Maple County", "Showroom expansion, 3,000 sq ft"),
    ("Fiona McAllister", "Mechanical", "2026-08-26", "Under Review", "Riverton County", "Commercial kitchen exhaust hood"),
    ("Willow Creek Apartments", "Plumbing", "2026-09-02", "Pending", "Harlan County", "Replace water risers in 24-unit complex"),
    ("Ahmed Farouk", "Electrical", "2026-09-09", "Approved", "Maple County", "Swimming pool bonding and lighting"),
    ("Lighthouse Cafe", "Building", "2026-09-16", "Rejected", "Riverton County", "Outdoor patio, exceeds lot coverage"),
    ("Greta Sorensen", "Demolition", "2026-09-23", "Under Review", "Cedar County", "Demolish fire-damaged house"),
    ("Redstone Logistics", "Electrical", "2026-10-01", "Under Review", "Harlan County", "Warehouse high-bay lighting retrofit"),
    ("Nathan Oduya", "Roofing", "2026-10-08", "Pending", "Maple County", "Flat roof membrane replacement"),
    ("Harvest Moon Brewery", "Plumbing", "2026-10-15", "Approved", "Cedar County", "Brewing floor drains and process piping"),
    ("Camille Dubois", "Building", "2026-10-22", "Pending", "Riverton County", "Second-floor addition, 800 sq ft"),
    ("Stonebridge Properties", "Mechanical", "2026-10-29", "Approved", "Maple County", "Replace boilers in office building"),
    ("Ravi Chandrasekar", "Electrical", "2026-11-04", "Pending", "Cedar County", "Home battery storage system"),
    ("Tidewater Credit Union", "Building", "2026-11-10", "Under Review", "Harlan County", "Drive-through teller canopy"),
    ("Elena Markovic", "Plumbing", "2026-11-13", "Pending", "Maple County", "Gas line extension to outdoor kitchen"),
    ("Alder Grove Senior Living", "Mechanical", "2026-11-17", "Pending", "Riverton County", "Ventilation upgrade, common areas"),
    ("Jasper Holloway", "Electrical", "2026-11-20", "Pending", "Harlan County", "Detached garage subpanel and lighting"),
]


def seed(db_path=None) -> int:
    """Create the table if needed and insert missing rows. Returns how many NEW rows were added."""
    path = init_db(db_path)
    conn = get_write_connection(path)
    added = 0
    try:
        for number, row in enumerate(PERMITS, start=1):
            permit_id = f"PRM-2026-{number:04d}"
            cur = conn.execute(
                "INSERT OR IGNORE INTO permits "
                "(permit_id, applicant_name, permit_type, application_date, status, county, description) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (permit_id, *row),
            )
            added += cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return added


if __name__ == "__main__":
    new_rows = seed()
    total = get_write_connection().execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    print(f"Seed complete: {new_rows} new record(s) added. Total records: {total}.")
