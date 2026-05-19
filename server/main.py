from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
from datetime import datetime, timedelta
from pydantic import BaseModel, Field
from mock_data import inventory_items, orders, demand_forecasts, backlog_items, spending_summary, monthly_spending, category_spending, recent_transactions, purchase_orders

app = FastAPI(title="Factory Inventory Management System")

# In-memory store for restocking orders submitted from the Restocking tab.
# Demo only — resets when the server restarts, since there is no database.
submitted_restocking_orders: List[dict] = []

# In-memory task store — resets on restart, no database.
in_memory_tasks: List[dict] = []

# Per-category delivery lead time (calendar days). Chosen to vary the UX, not
# from real supplier data — change here if you add a new category.
RESTOCKING_LEAD_TIME_DAYS = {
    "Circuit Boards": 14,
    "Sensors": 10,
    "Actuators": 21,
    "Controllers": 18,
    "Power Supplies": 12,
}
DEFAULT_LEAD_TIME_DAYS = 14

# Quarter mapping for date filtering
QUARTER_MAP = {
    'Q1-2025': ['2025-01', '2025-02', '2025-03'],
    'Q2-2025': ['2025-04', '2025-05', '2025-06'],
    'Q3-2025': ['2025-07', '2025-08', '2025-09'],
    'Q4-2025': ['2025-10', '2025-11', '2025-12']
}

def filter_by_month(items: list, month: Optional[str]) -> list:
    """Filter items by month/quarter based on order_date field"""
    if not month or month == 'all':
        return items

    if month.startswith('Q'):
        # Handle quarters
        if month in QUARTER_MAP:
            months = QUARTER_MAP[month]
            return [item for item in items if any(m in item.get('order_date', '') for m in months)]
    else:
        # Direct month match
        return [item for item in items if month in item.get('order_date', '')]

    return items

def apply_filters(items: list, warehouse: Optional[str] = None, category: Optional[str] = None,
                 status: Optional[str] = None) -> list:
    """Apply common filters to a list of items"""
    filtered = items

    if warehouse and warehouse != 'all':
        filtered = [item for item in filtered if item.get('warehouse') == warehouse]

    if category and category != 'all':
        filtered = [item for item in filtered if item.get('category', '').lower() == category.lower()]

    if status and status != 'all':
        filtered = [item for item in filtered if item.get('status', '').lower() == status.lower()]

    return filtered

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data models
class InventoryItem(BaseModel):
    id: str
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    unit_cost: float
    location: str
    last_updated: str

class Order(BaseModel):
    id: str
    order_number: str
    customer: str
    items: List[dict]
    status: str
    order_date: str
    expected_delivery: str
    total_value: float
    actual_delivery: Optional[str] = None
    warehouse: Optional[str] = None
    category: Optional[str] = None

class DemandForecast(BaseModel):
    id: str
    item_sku: str
    item_name: str
    current_demand: int
    forecasted_demand: int
    trend: str
    period: str

class BacklogItem(BaseModel):
    id: str
    order_id: str
    item_sku: str
    item_name: str
    quantity_needed: int
    quantity_available: int
    days_delayed: int
    priority: str
    has_purchase_order: Optional[bool] = False

class PurchaseOrder(BaseModel):
    id: str
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    status: str
    created_date: str
    notes: Optional[str] = None

class CreatePurchaseOrderRequest(BaseModel):
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    notes: Optional[str] = None

class Task(BaseModel):
    id: str
    title: str
    status: str
    created_date: str

class CreateTaskRequest(BaseModel):
    title: str

# API endpoints
@app.get("/")
def root():
    return {"message": "Factory Inventory Management System API", "version": "1.0.0"}

@app.get("/api/inventory", response_model=List[InventoryItem])
def get_inventory(
    warehouse: Optional[str] = None,
    category: Optional[str] = None
):
    """Get all inventory items with optional filtering"""
    return apply_filters(inventory_items, warehouse, category)

@app.get("/api/inventory/{item_id}", response_model=InventoryItem)
def get_inventory_item(item_id: str):
    """Get a specific inventory item"""
    item = next((item for item in inventory_items if item["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

@app.get("/api/orders", response_model=List[Order])
def get_orders(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get all orders with optional filtering"""
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)
    return filtered_orders

@app.get("/api/orders/{order_id}", response_model=Order)
def get_order(order_id: str):
    """Get a specific order"""
    order = next((order for order in orders if order["id"] == order_id), None)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@app.get("/api/demand", response_model=List[DemandForecast])
def get_demand_forecasts():
    """Get demand forecasts"""
    return demand_forecasts

@app.get("/api/backlog", response_model=List[BacklogItem])
def get_backlog():
    """Get backlog items with purchase order status"""
    # Add has_purchase_order flag to each backlog item
    result = []
    for item in backlog_items:
        item_dict = dict(item)
        # Check if this backlog item has a purchase order
        has_po = any(po["backlog_item_id"] == item["id"] for po in purchase_orders)
        item_dict["has_purchase_order"] = has_po
        result.append(item_dict)
    return result

@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get summary statistics for dashboard with optional filtering"""
    # Filter inventory
    filtered_inventory = apply_filters(inventory_items, warehouse, category)

    # Filter orders
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)

    total_inventory_value = sum(item["quantity_on_hand"] * item["unit_cost"] for item in filtered_inventory)
    low_stock_items = len([item for item in filtered_inventory if item["quantity_on_hand"] <= item["reorder_point"]])
    pending_orders = len([order for order in filtered_orders if order["status"] in ["Processing", "Backordered"]])
    total_backlog_items = len(backlog_items)

    return {
        "total_inventory_value": round(total_inventory_value, 2),
        "low_stock_items": low_stock_items,
        "pending_orders": pending_orders,
        "total_backlog_items": total_backlog_items,
        "total_orders_value": sum(order["total_value"] for order in filtered_orders)
    }

@app.get("/api/spending/summary")
def get_spending_summary():
    """Get spending summary statistics"""
    return spending_summary

@app.get("/api/spending/monthly")
def get_monthly_spending():
    """Get monthly spending breakdown"""
    return monthly_spending

@app.get("/api/spending/categories")
def get_category_spending():
    """Get spending by category"""
    return category_spending

@app.get("/api/spending/transactions")
def get_recent_transactions():
    """Get recent transactions"""
    return recent_transactions

@app.get("/api/reports/quarterly")
def get_quarterly_reports():
    """Get quarterly performance reports"""
    # Calculate quarterly statistics from orders
    quarters = {}

    for order in orders:
        order_date = order.get('order_date', '')
        # Determine quarter
        if '2025-01' in order_date or '2025-02' in order_date or '2025-03' in order_date:
            quarter = 'Q1-2025'
        elif '2025-04' in order_date or '2025-05' in order_date or '2025-06' in order_date:
            quarter = 'Q2-2025'
        elif '2025-07' in order_date or '2025-08' in order_date or '2025-09' in order_date:
            quarter = 'Q3-2025'
        elif '2025-10' in order_date or '2025-11' in order_date or '2025-12' in order_date:
            quarter = 'Q4-2025'
        else:
            continue

        if quarter not in quarters:
            quarters[quarter] = {
                'quarter': quarter,
                'total_orders': 0,
                'total_revenue': 0,
                'delivered_orders': 0,
                'avg_order_value': 0
            }

        quarters[quarter]['total_orders'] += 1
        quarters[quarter]['total_revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            quarters[quarter]['delivered_orders'] += 1

    # Calculate averages and fulfillment rate
    result = []
    for q, data in quarters.items():
        if data['total_orders'] > 0:
            data['avg_order_value'] = round(data['total_revenue'] / data['total_orders'], 2)
            data['fulfillment_rate'] = round((data['delivered_orders'] / data['total_orders']) * 100, 1)
        result.append(data)

    # Sort by quarter
    result.sort(key=lambda x: x['quarter'])
    return result

@app.get("/api/reports/monthly-trends")
def get_monthly_trends():
    """Get month-over-month trends"""
    months = {}

    for order in orders:
        order_date = order.get('order_date', '')
        if not order_date:
            continue

        # Extract month (format: YYYY-MM-DD)
        month = order_date[:7]  # Gets YYYY-MM

        if month not in months:
            months[month] = {
                'month': month,
                'order_count': 0,
                'revenue': 0,
                'delivered_count': 0
            }

        months[month]['order_count'] += 1
        months[month]['revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            months[month]['delivered_count'] += 1

    # Convert to list and sort
    result = list(months.values())
    result.sort(key=lambda x: x['month'])
    return result

# ---------------------------------------------------------------------------
# Restocking feature
# ---------------------------------------------------------------------------
# Recommends items to restock based on demand forecasts + current inventory,
# capped by a user-supplied budget. Submitted orders are kept in-memory and
# surface in the Orders page under a "Submitted Orders" section.

class RestockingItem(BaseModel):
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    forecasted_demand: int
    # gap is what we'd need to buy to cover forecast; recommended_qty is the
    # amount that actually fits in the user's budget (may be < gap).
    gap: int
    recommended_qty: int
    unit_cost: float
    total_cost: float
    trend: str
    lead_time_days: int

class RestockingRecommendationResponse(BaseModel):
    budget: float
    total_cost: float
    item_count: int
    items: List[RestockingItem]

class SubmittedOrderItemIn(BaseModel):
    sku: str
    quantity: int
    unit_cost: float

class SubmitRestockingOrderRequest(BaseModel):
    items: List[SubmittedOrderItemIn]
    # Optional human-friendly note (e.g. budget used) — purely informational.
    budget: Optional[float] = None

class SubmittedOrderItem(BaseModel):
    sku: str
    name: str
    quantity: int
    unit_cost: float
    line_total: float

class SubmittedOrder(BaseModel):
    id: str
    order_number: str
    submitted_at: str
    expected_delivery: str
    lead_time_days: int
    status: str
    total_value: float
    item_count: int
    items: List[SubmittedOrderItem]
    budget: Optional[float] = None


def _build_restocking_candidates(warehouse: Optional[str], category: Optional[str]) -> list[dict]:
    """Join demand forecasts with inventory rows, optionally filtered.

    Returns a list of candidate dicts ordered by *priority* — items whose
    forecast outpaces current stock most aggressively come first. We rank by
    (trend weight) then (gap ratio) so the first thing the user sees is the
    item most likely to stock out under the forecast.
    """
    candidates = []
    trend_weight = {"increasing": 0, "stable": 1, "decreasing": 2}

    # Filter inventory once up front so we don't repeat the work per forecast.
    filtered_inventory = apply_filters(inventory_items, warehouse, category)
    inventory_by_sku = {item["sku"]: item for item in filtered_inventory}

    for forecast in demand_forecasts:
        inv = inventory_by_sku.get(forecast["item_sku"])
        if not inv:
            # Either no matching inventory row, or filtered out by warehouse/category.
            continue
        gap = max(0, forecast["forecasted_demand"] - inv["quantity_on_hand"])
        if gap <= 0:
            # Already have enough on hand — no need to recommend.
            continue
        # gap_ratio normalises "how big a problem is this" against current stock,
        # so a low-volume SKU with a 100% gap doesn't lose to a high-volume one
        # whose gap is small relative to its existing pile.
        gap_ratio = gap / max(1, inv["quantity_on_hand"])
        candidates.append({
            "sku": inv["sku"],
            "name": inv["name"],
            "category": inv["category"],
            "warehouse": inv["warehouse"],
            "quantity_on_hand": inv["quantity_on_hand"],
            "forecasted_demand": forecast["forecasted_demand"],
            "gap": gap,
            "unit_cost": inv["unit_cost"],
            "trend": forecast["trend"],
            "lead_time_days": RESTOCKING_LEAD_TIME_DAYS.get(inv["category"], DEFAULT_LEAD_TIME_DAYS),
            "_priority": (trend_weight.get(forecast["trend"], 3), -gap_ratio),
        })

    candidates.sort(key=lambda c: c["_priority"])
    return candidates


def _allocate_within_budget(candidates: list[dict], budget: float) -> list[dict]:
    """Greedily fit items into the budget in priority order.

    For each candidate we first try to cover the *full* gap. If that exceeds the
    remaining budget we shrink the quantity to whatever the remaining budget
    can afford. We stop only when the budget is too low to buy a single extra
    unit of the highest-priority remaining item.
    """
    remaining = float(budget)
    chosen: list[dict] = []

    for cand in candidates:
        if remaining <= 0:
            break
        unit_cost = cand["unit_cost"]
        if unit_cost <= 0:
            continue

        # How many units of this item can we afford, capped by the gap?
        affordable_qty = int(remaining // unit_cost)
        qty = min(cand["gap"], affordable_qty)
        if qty <= 0:
            continue

        line_total = round(qty * unit_cost, 2)
        item = {k: v for k, v in cand.items() if not k.startswith("_")}
        item["recommended_qty"] = qty
        item["total_cost"] = line_total
        chosen.append(item)
        remaining -= line_total

    return chosen


@app.get("/api/restocking/recommendations", response_model=RestockingRecommendationResponse)
def get_restocking_recommendations(
    budget: float,
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
):
    """Recommend which items to restock under a budget.

    Pulls from demand forecasts + inventory, filtered by warehouse/category if
    requested. Quantities are sized to the gap between forecasted demand and
    current stock, then squeezed into the user's budget.
    """
    if budget < 0:
        raise HTTPException(status_code=400, detail="Budget must be non-negative")

    candidates = _build_restocking_candidates(warehouse, category)
    chosen = _allocate_within_budget(candidates, budget)

    return {
        "budget": round(budget, 2),
        "total_cost": round(sum(item["total_cost"] for item in chosen), 2),
        "item_count": len(chosen),
        "items": chosen,
    }


@app.get("/api/restocking/orders", response_model=List[SubmittedOrder])
def list_submitted_restocking_orders():
    """All restocking orders submitted in this server session."""
    # Most recent first — matches how a user reads them in the Orders tab.
    return list(reversed(submitted_restocking_orders))


@app.post("/api/restocking/orders", response_model=SubmittedOrder, status_code=201)
def submit_restocking_order(payload: SubmitRestockingOrderRequest):
    """Persist a restocking order in-memory and return the saved record."""
    if not payload.items:
        raise HTTPException(status_code=400, detail="Order must contain at least one item")

    # Resolve each SKU against current inventory to attach a friendly name and
    # to use the *current* category for the lead time (in case the request body
    # was stale).
    inventory_by_sku = {item["sku"]: item for item in inventory_items}
    line_items: list[dict] = []
    longest_lead = 0

    for line in payload.items:
        inv = inventory_by_sku.get(line.sku)
        if not inv:
            raise HTTPException(status_code=400, detail=f"Unknown SKU: {line.sku}")
        if line.quantity <= 0:
            # Skip empty lines silently — the UI may submit a zeroed-out row
            # when the user dragged the budget slider down to nothing.
            continue
        category_lead = RESTOCKING_LEAD_TIME_DAYS.get(inv["category"], DEFAULT_LEAD_TIME_DAYS)
        longest_lead = max(longest_lead, category_lead)
        line_total = round(line.quantity * line.unit_cost, 2)
        line_items.append({
            "sku": line.sku,
            "name": inv["name"],
            "quantity": line.quantity,
            "unit_cost": line.unit_cost,
            "line_total": line_total,
        })

    if not line_items:
        raise HTTPException(status_code=400, detail="Order has no items with quantity > 0")

    # Order ID/number are derived from the existing list size — fine for a demo,
    # but if you replace this with a DB make sure these are properly unique.
    next_index = len(submitted_restocking_orders) + 1
    now = datetime.utcnow()
    order = {
        "id": f"RSTK-{next_index:04d}",
        "order_number": f"RSTK-{now.strftime('%Y%m%d')}-{next_index:04d}",
        "submitted_at": now.isoformat(timespec="seconds") + "Z",
        "expected_delivery": (now + timedelta(days=longest_lead)).date().isoformat(),
        "lead_time_days": longest_lead,
        "status": "Submitted",
        "total_value": round(sum(item["line_total"] for item in line_items), 2),
        "item_count": len(line_items),
        "items": line_items,
        "budget": payload.budget,
    }
    submitted_restocking_orders.append(order)
    return order


@app.get("/api/tasks", response_model=List[Task])
def get_tasks():
    return in_memory_tasks


@app.post("/api/tasks", response_model=Task, status_code=201)
def create_task(payload: CreateTaskRequest):
    task = {
        "id": f"task-{len(in_memory_tasks) + 1}",
        "title": payload.title,
        "status": "pending",
        "created_date": datetime.utcnow().date().isoformat(),
    }
    in_memory_tasks.append(task)
    return task


@app.delete("/api/tasks/{task_id}", status_code=204)
def delete_task(task_id: str):
    global in_memory_tasks
    original_len = len(in_memory_tasks)
    in_memory_tasks = [t for t in in_memory_tasks if t["id"] != task_id]
    if len(in_memory_tasks) == original_len:
        raise HTTPException(status_code=404, detail="Task not found")


@app.patch("/api/tasks/{task_id}", response_model=Task)
def toggle_task(task_id: str):
    task = next((t for t in in_memory_tasks if t["id"] == task_id), None)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    task["status"] = "completed" if task["status"] == "pending" else "pending"
    return task


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
