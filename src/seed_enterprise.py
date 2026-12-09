"""Create the multi-table enterprise SQLite database for Schema RAG & benchmarking.

Contains 10 realistic tables for QuickBite Restaurant Group:
customers, stores, menu_items, orders, order_items, employees,
suppliers, inventory, marketing_campaigns, support_tickets.

Usage:
    python -m src.seed_enterprise
"""

from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from src.database import DB_DIR, get_row_count, get_table_names

ENTERPRISE_DB_FILE = DB_DIR / "enterprise.db"

TABLE_DESCRIPTIONS: dict[str, str] = {
    "customers": (
        "Registered customer accounts with full name, email, city, loyalty tier "
        "(Bronze, Silver, Gold, Platinum), signup date, and accumulated reward points."
    ),
    "stores": (
        "Physical restaurant store locations with store name, city, geographic region, "
        "opening year, drive-thru availability, seating capacity, and monthly rent in USD."
    ),
    "menu_items": (
        "Food and beverage menu catalog including item name, category (Burgers, Chicken, "
        "Sides, Beverages, Desserts, Salads), selling price, unit cost, calories, "
        "vegetarian flag, and active status."
    ),
    "orders": (
        "Customer purchase orders linking customers and stores, including order date, "
        "ordering channel (In-Store, Drive-Thru, Mobile App, Delivery), payment method, "
        "total order amount in USD, preparation time in seconds, and order status."
    ),
    "order_items": (
        "Individual line items within each order, linking order_id and item_id with "
        "quantity ordered and unit price in USD for item-level sales and revenue analysis."
    ),
    "employees": (
        "Restaurant staff roster with employee full name, assigned store_id, job role "
        "(Store Manager, Shift Lead, Kitchen Crew, Cashier, Delivery Coordinator), "
        "hourly wage in USD, hire date, and full-time status."
    ),
    "suppliers": (
        "Approved food and packaging vendors with supplier name, supply category, "
        "country of origin, delivery lead time in days, and reliability score (1.0 to 5.0)."
    ),
    "inventory": (
        "Current ingredient stock levels per store and supplier, including ingredient name, "
        "stock quantity in kilograms, reorder threshold in kilograms, and last restock date."
    ),
    "marketing_campaigns": (
        "Advertising and promotional campaigns with campaign name, marketing channel, "
        "start and end dates, campaign budget in USD, conversion count, and attributed revenue."
    ),
    "support_tickets": (
        "Customer service support tickets linked to customers and orders, tracking issue "
        "category, priority level (Low, Medium, High, Urgent), ticket status, creation date, "
        "and resolution time in hours."
    ),
}


def seed_enterprise(db_path: Path | str | None = None) -> dict[str, int]:
    """Generate the deterministic 10-table enterprise SQLite database.

    Returns:
        Dictionary mapping table name to row count.
    """
    target_db = Path(db_path) if db_path is not None else ENTERPRISE_DB_FILE
    target_db.parent.mkdir(parents=True, exist_ok=True)
    if target_db.exists():
        target_db.unlink()

    rng = random.Random(42)
    conn = sqlite3.connect(str(target_db))
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE customers (
            customer_id INTEGER PRIMARY KEY,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL,
            city TEXT NOT NULL,
            loyalty_tier TEXT NOT NULL,
            signup_date TEXT NOT NULL,
            total_points INTEGER NOT NULL
        );

        CREATE TABLE stores (
            store_id INTEGER PRIMARY KEY,
            store_name TEXT NOT NULL,
            city TEXT NOT NULL,
            region TEXT NOT NULL,
            opened_year INTEGER NOT NULL,
            drive_thru INTEGER NOT NULL,
            seating_capacity INTEGER NOT NULL,
            monthly_rent_usd REAL NOT NULL
        );

        CREATE TABLE menu_items (
            item_id INTEGER PRIMARY KEY,
            item_name TEXT NOT NULL,
            category TEXT NOT NULL,
            price_usd REAL NOT NULL,
            cost_usd REAL NOT NULL,
            calories INTEGER NOT NULL,
            is_vegetarian INTEGER NOT NULL,
            is_active INTEGER NOT NULL
        );

        CREATE TABLE orders (
            order_id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            store_id INTEGER NOT NULL,
            order_date TEXT NOT NULL,
            channel TEXT NOT NULL,
            payment_method TEXT NOT NULL,
            total_usd REAL NOT NULL,
            prep_time_seconds INTEGER NOT NULL,
            status TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
            FOREIGN KEY (store_id) REFERENCES stores(store_id)
        );

        CREATE TABLE order_items (
            order_item_id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL,
            item_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price_usd REAL NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders(order_id),
            FOREIGN KEY (item_id) REFERENCES menu_items(item_id)
        );

        CREATE TABLE employees (
            employee_id INTEGER PRIMARY KEY,
            full_name TEXT NOT NULL,
            store_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            hourly_wage_usd REAL NOT NULL,
            hire_date TEXT NOT NULL,
            full_time INTEGER NOT NULL,
            FOREIGN KEY (store_id) REFERENCES stores(store_id)
        );

        CREATE TABLE suppliers (
            supplier_id INTEGER PRIMARY KEY,
            supplier_name TEXT NOT NULL,
            category TEXT NOT NULL,
            country TEXT NOT NULL,
            lead_time_days INTEGER NOT NULL,
            reliability_score REAL NOT NULL
        );

        CREATE TABLE inventory (
            inventory_id INTEGER PRIMARY KEY,
            store_id INTEGER NOT NULL,
            supplier_id INTEGER NOT NULL,
            ingredient_name TEXT NOT NULL,
            stock_kg REAL NOT NULL,
            reorder_level_kg REAL NOT NULL,
            last_restocked TEXT NOT NULL,
            FOREIGN KEY (store_id) REFERENCES stores(store_id),
            FOREIGN KEY (supplier_id) REFERENCES suppliers(supplier_id)
        );

        CREATE TABLE marketing_campaigns (
            campaign_id INTEGER PRIMARY KEY,
            campaign_name TEXT NOT NULL,
            channel TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            budget_usd REAL NOT NULL,
            conversions INTEGER NOT NULL,
            revenue_attributed_usd REAL NOT NULL
        );

        CREATE TABLE support_tickets (
            ticket_id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            order_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            priority TEXT NOT NULL,
            status TEXT NOT NULL,
            created_date TEXT NOT NULL,
            resolution_hours REAL NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
            FOREIGN KEY (order_id) REFERENCES orders(order_id)
        );
        """
    )

    # 1. Stores (12)
    stores_data = [
        (1, "QuickBite Midtown", "New York", "Northeast", 2018, 0, 85, 18500.0),
        (2, "QuickBite Brooklyn Heights", "New York", "Northeast", 2020, 1, 70, 14200.0),
        (3, "QuickBite Loop Central", "Chicago", "Midwest", 2017, 0, 95, 13800.0),
        (4, "QuickBite Lincoln Park", "Chicago", "Midwest", 2021, 1, 65, 11400.0),
        (5, "QuickBite Congress Ave", "Austin", "South", 2019, 1, 90, 10500.0),
        (6, "QuickBite Domain North", "Austin", "South", 2022, 1, 80, 11200.0),
        (7, "QuickBite Pike Place", "Seattle", "West", 2018, 0, 75, 15100.0),
        (8, "QuickBite Bellevue Way", "Seattle", "West", 2023, 1, 88, 12900.0),
        (9, "QuickBite LoDo Plaza", "Denver", "West", 2020, 1, 78, 10800.0),
        (10, "QuickBite Cherry Creek", "Denver", "West", 2022, 1, 72, 11600.0),
        (11, "QuickBite Brickell", "Miami", "South", 2019, 0, 82, 14900.0),
        (12, "QuickBite Coral Gables", "Miami", "South", 2021, 1, 76, 12400.0),
    ]
    cur.executemany(
        "INSERT INTO stores VALUES (?, ?, ?, ?, ?, ?, ?, ?)", stores_data
    )

    # 2. Menu items (20)
    menu_data = [
        (1, "Classic Smash Burger", "Burgers", 7.99, 2.40, 620, 0, 1),
        (2, "Double Cheese Deluxe", "Burgers", 9.99, 3.10, 840, 0, 1),
        (3, "Veggie Garden Burger", "Burgers", 8.49, 2.60, 510, 1, 1),
        (4, "Smoky BBQ Bacon Burger", "Burgers", 10.49, 3.40, 890, 0, 1),
        (5, "Crispy Chicken Sandwich", "Chicken", 8.29, 2.35, 610, 0, 1),
        (6, "Spicy Chicken Tenders (5pc)", "Chicken", 7.49, 2.10, 560, 0, 1),
        (7, "Grilled Chicken Wrap", "Chicken", 7.99, 2.50, 440, 0, 1),
        (8, "Golden French Fries", "Sides", 3.49, 0.70, 360, 1, 1),
        (9, "Sweet Potato Fries", "Sides", 4.29, 0.95, 390, 1, 1),
        (10, "Crispy Onion Rings", "Sides", 3.99, 0.85, 410, 1, 1),
        (11, "Side Garden Salad", "Salads", 4.99, 1.30, 180, 1, 1),
        (12, "Southwest Quinoa Bowl", "Salads", 9.49, 2.90, 460, 1, 1),
        (13, "Caesar Chicken Salad", "Salads", 9.79, 2.85, 490, 0, 1),
        (14, "Cola Classic (Medium)", "Beverages", 2.49, 0.30, 210, 1, 1),
        (15, "Fresh Lemonade", "Beverages", 3.29, 0.55, 170, 1, 1),
        (16, "Iced Cold Brew Coffee", "Beverages", 3.99, 0.75, 45, 1, 1),
        (17, "Sparkling Mineral Water", "Beverages", 2.29, 0.40, 0, 1, 1),
        (18, "Vanilla Bean Shake", "Desserts", 4.99, 1.15, 540, 1, 1),
        (19, "Warm Apple Turnover", "Desserts", 2.99, 0.65, 290, 1, 1),
        (20, "Seasonal Pumpkin Shake", "Desserts", 5.49, 1.35, 590, 1, 0),
    ]
    cur.executemany(
        "INSERT INTO menu_items VALUES (?, ?, ?, ?, ?, ?, ?, ?)", menu_data
    )
    menu_price = {row[0]: row[3] for row in menu_data}

    # 3. Customers (120)
    first_names = [
        "Liam", "Olivia", "Noah", "Emma", "Ava", "Elijah", "Sophia", "Mateo",
        "Isabella", "Lucas", "Mia", "Ethan", "Amelia", "Aiden", "Harper", "Priya",
        "Arjun", "Mei", "Carlos", "Hannah", "Devon", "Zoe", "Marcus", "Chloe",
    ]
    last_names = [
        "Patel", "Smith", "Garcia", "Kim", "Johnson", "Chen", "Brown", "Martinez",
        "Davis", "Wilson", "Nguyen", "Taylor", "Anderson", "Thomas", "Moore",
    ]
    cities = ["New York", "Chicago", "Austin", "Seattle", "Denver", "Miami"]
    customers_data = []
    for cid in range(1, 121):
        fname = rng.choice(first_names)
        lname = rng.choice(last_names)
        city = cities[(cid - 1) % len(cities)]
        pts = rng.choices(
            [rng.randint(50, 480), rng.randint(520, 1450), rng.randint(1550, 3900), rng.randint(4100, 7200)],
            weights=[40, 30, 20, 10],
        )[0]
        if pts < 500:
            tier = "Bronze"
        elif pts < 1500:
            tier = "Silver"
        elif pts < 4000:
            tier = "Gold"
        else:
            tier = "Platinum"
        signup = date(2022, 1, 1) + timedelta(days=rng.randint(0, 1300))
        customers_data.append(
            (cid, f"{fname} {lname}", f"{fname.lower()}.{lname.lower()}{cid}@example.com", city, tier, signup.isoformat(), pts)
        )
    cur.executemany(
        "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?, ?)", customers_data
    )

    # 4. Orders (400) & Order Items (~920)
    channels = ["In-Store", "Drive-Thru", "Mobile App", "Delivery"]
    payments = ["Credit Card", "Debit Card", "Apple Pay", "Cash", "Gift Card"]
    statuses = ["Completed", "Completed", "Completed", "Completed", "Completed", "Completed", "Completed", "Completed", "Refunded", "Cancelled"]
    orders_data = []
    order_items_data = []
    oi_id = 1
    active_item_ids = [row[0] for row in menu_data if row[7] == 1]

    for oid in range(1, 401):
        cid = rng.randint(1, 120)
        sid = rng.randint(1, 12)
        order_dt = date(2025, 1, 1) + timedelta(days=rng.randint(0, 364))
        channel = rng.choices(channels, weights=[28, 32, 25, 15])[0]
        payment = rng.choice(payments)
        status = rng.choice(statuses)
        prep_sec = rng.randint(95, 290) if channel != "Delivery" else rng.randint(140, 360)

        num_lines = rng.randint(1, 4)
        chosen_items = rng.sample(active_item_ids, num_lines)
        total = 0.0
        for item_id in chosen_items:
            qty = rng.choices([1, 2, 3], weights=[70, 22, 8])[0]
            price = menu_price[item_id]
            total += qty * price
            order_items_data.append((oi_id, oid, item_id, qty, price))
            oi_id += 1

        orders_data.append(
            (oid, cid, sid, order_dt.isoformat(), channel, payment, round(total, 2), prep_sec, status)
        )

    cur.executemany(
        "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", orders_data
    )
    cur.executemany(
        "INSERT INTO order_items VALUES (?, ?, ?, ?, ?)", order_items_data
    )

    # 5. Employees (60 — 5 per store)
    roles_wages = [
        ("Store Manager", 32.50, 1),
        ("Shift Lead", 22.00, 1),
        ("Kitchen Crew", 17.50, 1),
        ("Cashier", 16.25, 0),
        ("Delivery Coordinator", 18.00, 0),
    ]
    employees_data = []
    eid = 1
    for sid in range(1, 13):
        for role, base_wage, ft in roles_wages:
            fname = rng.choice(first_names)
            lname = rng.choice(last_names)
            wage = round(base_wage + rng.uniform(-1.0, 2.5), 2)
            hire_dt = date(2019, 1, 1) + timedelta(days=rng.randint(0, 2100))
            employees_data.append((eid, f"{fname} {lname}", sid, role, wage, hire_dt.isoformat(), ft))
            eid += 1
    cur.executemany(
        "INSERT INTO employees VALUES (?, ?, ?, ?, ?, ?, ?)", employees_data
    )

    # 6. Suppliers (10)
    suppliers_data = [
        (1, "Heartland Prime Beef", "Beef", "USA", 2, 4.8),
        (2, "SunValley Poultry Farms", "Poultry", "USA", 2, 4.6),
        (3, "GreenLeaf Local Produce", "Produce", "USA", 1, 4.9),
        (4, "Alpine Dairy Co-op", "Dairy", "USA", 2, 4.5),
        (5, "Golden Crust Bakeries", "Bakery", "USA", 1, 4.7),
        (6, "EcoPack Compostables", "Packaging", "Canada", 4, 4.4),
        (7, "ClearStream Beverages", "Beverages", "USA", 3, 4.3),
        (8, "Pacific Spice & Sauce", "Condiments", "Mexico", 5, 3.9),
        (9, "Prairie Potato Growers", "Produce", "USA", 2, 4.6),
        (10, "Metro Paper & Cups", "Packaging", "USA", 3, 4.1),
    ]
    cur.executemany(
        "INSERT INTO suppliers VALUES (?, ?, ?, ?, ?, ?)", suppliers_data
    )

    # 7. Inventory (72 — 6 core ingredients per store)
    ingredients = [
        ("Ground Beef Patties", 1, 45.0),
        ("Chicken Breast Fillets", 2, 35.0),
        ("Fresh Lettuce & Tomatoes", 3, 25.0),
        ("Brioche Burger Buns", 5, 30.0),
        ("Frozen Cut Potatoes", 9, 50.0),
        ("Compostable Food Boxes", 6, 40.0),
    ]
    inventory_data = []
    inv_id = 1
    for sid in range(1, 13):
        for ing_name, sup_id, reorder_lvl in ingredients:
            stock = round(rng.uniform(reorder_lvl * 0.5, reorder_lvl * 2.4), 1)
            restocked = date(2025, 12, 1) + timedelta(days=rng.randint(0, 28))
            inventory_data.append((inv_id, sid, sup_id, ing_name, stock, reorder_lvl, restocked.isoformat()))
            inv_id += 1
    cur.executemany(
        "INSERT INTO inventory VALUES (?, ?, ?, ?, ?, ?, ?)", inventory_data
    )

    # 8. Marketing campaigns (12)
    campaigns_data = [
        (1, "New Year Healthy Bowls", "Social Media", "2025-01-05", "2025-01-31", 12000.0, 1450, 38200.0),
        (2, "App First Order 20% Off", "App Push", "2025-02-01", "2025-02-28", 8500.0, 2100, 49500.0),
        (3, "Spring Crispy Chicken Drop", "Influencer", "2025-03-10", "2025-04-10", 18000.0, 2680, 67400.0),
        (4, "Earth Day Compostable Pledge", "Email", "2025-04-15", "2025-04-30", 4500.0, 920, 21300.0),
        (5, "Summer Shake Happy Hour", "Social Media", "2025-06-01", "2025-07-15", 15000.0, 3120, 74800.0),
        (6, "Drive-Thru Speed Challenge", "Billboard", "2025-07-01", "2025-08-15", 22000.0, 1890, 51200.0),
        (7, "Back to Campus Value Meal", "Local Radio", "2025-08-20", "2025-09-20", 9500.0, 1340, 31900.0),
        (8, "Gold Tier Double Points Week", "Email", "2025-09-15", "2025-09-22", 3200.0, 1620, 44100.0),
        (9, "Autumn Pumpkin Shake Launch", "Influencer", "2025-10-01", "2025-10-31", 14000.0, 2240, 58900.0),
        (10, "Mobile Order Lunch Express", "App Push", "2025-10-15", "2025-11-15", 7000.0, 2490, 62300.0),
        (11, "Holiday Family Bundle", "Social Media", "2025-11-20", "2025-12-26", 25000.0, 4150, 118400.0),
        (12, "Year-End Loyalty Cashback", "Email", "2025-12-15", "2025-12-31", 5500.0, 1780, 47600.0),
    ]
    cur.executemany(
        "INSERT INTO marketing_campaigns VALUES (?, ?, ?, ?, ?, ?, ?, ?)", campaigns_data
    )

    # 9. Support tickets (80)
    ticket_cats = ["Missing Item", "Cold Food", "Billing Issue", "App Bug", "Delivery Delay"]
    priorities = [("Low", 12.0, 52.0), ("Medium", 4.0, 28.0), ("High", 1.5, 9.0), ("Urgent", 0.4, 3.2)]
    ticket_statuses = ["Resolved", "Resolved", "Resolved", "Open", "Escalated"]
    tickets_data = []
    for tid in range(1, 81):
        order_row = orders_data[(tid * 5 - 1) % len(orders_data)]
        oid = order_row[0]
        cid = order_row[1]
        cat = rng.choice(ticket_cats)
        prio, min_h, max_h = rng.choices(priorities, weights=[25, 35, 25, 15])[0]
        t_status = rng.choice(ticket_statuses)
        res_hours = round(rng.uniform(min_h, max_h), 1)
        tickets_data.append((tid, cid, oid, cat, prio, t_status, order_row[3], res_hours))
    cur.executemany(
        "INSERT INTO support_tickets VALUES (?, ?, ?, ?, ?, ?, ?, ?)", tickets_data
    )

    conn.commit()
    conn.close()

    counts = {t: get_row_count(str(target_db), t) for t in get_table_names(str(target_db))}
    return counts


if __name__ == "__main__":
    counts = seed_enterprise()
    print(f"Created enterprise database at '{ENTERPRISE_DB_FILE}' with {len(counts)} tables:")
    for table, cnt in counts.items():
        print(f"  {table}: {cnt} rows")
