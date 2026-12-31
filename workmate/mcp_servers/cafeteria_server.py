"""Cafeteria MCP server: search the menu (retrieval), food details,
meal wallet and ordering.

Run it on its own with:  python -m workmate.mcp_servers.cafeteria_server  (port 8003)
"""
from __future__ import annotations

from typing import Literal

from fastmcp import FastMCP

from workmate import db
from workmate.retriever import menu_retriever

mcp = FastMCP("workmate-cafeteria", instructions="Office cafeteria tools: menu search, wallet and orders.")

Diet = Literal["any", "veg", "non-veg", "egg"]


def _me() -> str:
    return db.current_emp.get()


def _card(item: dict) -> dict:
    return {k: item[k] for k in ("food_id", "food_name", "counter", "diet", "price", "calories", "protein_g",
                                 "rating", "spice")}


@mcp.tool
def search_menu(query: str = "", diet: Diet = "any", max_price: int = 0,
                max_calories: int = 0, min_protein_g: int = 0, limit: int = 5) -> list[dict]:
    """Find cafeteria dishes that match what the user wants, e.g. query="spicy paneer", diet="veg",
    max_price=150, min_protein_g=20 (use min_protein_g=20 for "high protein", max_calories=400 for "light").
    A filter set to 0 is not used. Results are ranked by how well they match."""
    items = db.menu_items()

    def ok(i: dict) -> bool:
        return ((diet == "any" or i["diet"] == diet)
                and (not max_price or i["price"] <= max_price)
                and (not max_calories or i["calories"] <= max_calories)
                and (not min_protein_g or i["protein_g"] >= min_protein_g))

    if query.strip():
        ranked = [items[i] for i, _ in menu_retriever(items).search(query, k=len(items))]
    else:
        ranked = sorted(items, key=lambda i: -i["rating"])
    hits = [_card(i) for i in ranked if ok(i)][: max(1, min(limit, 10))]
    return hits or [{"note": "No dish matches all of these filters."}]


@mcp.tool
def get_food_details(food_id: str) -> dict:
    """Full details of one dish (ingredients, description, nutrition) by its food ID, e.g. F101."""
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM menu WHERE food_id=?", (food_id.strip().upper(),)).fetchone()
    return dict(row) if row else {"error": f"No dish with ID {food_id}"}


@mcp.tool
def get_wallet_balance() -> dict:
    """Meal wallet balance of the logged-in employee, in rupees."""
    return {"balance_rupees": db.wallet(_me())}


@mcp.tool
def place_order(food_id: str, quantity: int = 1) -> dict:
    """Order a dish for the logged-in employee and pay from the meal wallet.
    Only call this when the user clearly asked to order a specific dish."""
    fid = food_id.strip().upper()
    qty = max(1, min(int(quantity), 5))
    emp = _me()
    with db.connect() as conn:
        item = conn.execute("SELECT * FROM menu WHERE food_id=?", (fid,)).fetchone()
        if not item:
            return {"ok": False, "error": f"No dish with ID {fid}"}
        balance = conn.execute("SELECT balance FROM wallets WHERE emp_id=?", (emp,)).fetchone()["balance"]
        cost = item["price"] * qty
        if balance < cost:
            return {"ok": False, "error": f"Not enough wallet balance: costs {cost}, you have {balance}."}
        _, amount = db._insert_order(conn, emp, fid, qty)
    return {"ok": True, "food": item["food_name"], "quantity": qty, "paid_rupees": amount,
            "wallet_left": balance - amount, "pickup": item["counter"]}


@mcp.tool
def list_my_orders(limit: int = 10) -> list[dict]:
    """The logged-in employee's recent cafeteria orders, newest first."""
    return db.orders(_me(), limit=max(1, min(limit, 50)))


if __name__ == "__main__":
    db.current_db.set(db.ensure_shared_db())
    mcp.run(transport="http", host="0.0.0.0", port=8003)
