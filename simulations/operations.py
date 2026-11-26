"""Historial ficticio de fabricación, compras y movimientos de materiales."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from simulations.catalog import Catalog, load_catalog
from simulations.demand import DemandHistory, draw, generate_demand

OPERATIONS_VERSION = 1
ZERO = Decimal(0)


@dataclass(frozen=True)
class Plan:
    plan_id: str
    product_code: str
    bom_version: int
    created_on: date
    planned_on: date
    planned_quantity: int
    completed_quantity: int


@dataclass(frozen=True)
class ProductService:
    day: date
    product_code: str
    requested_quantity: int
    fulfilled_quantity: int
    missing_from_stock: int
    missing_from_plan: int
    limiting_materials: tuple[str, ...]


@dataclass(frozen=True)
class MaterialDay:
    day: date
    material_code: str
    unit: str
    opening_quantity: Decimal
    closing_quantity: Decimal
    direct_requested: Decimal
    direct_fulfilled: Decimal
    direct_missing: Decimal
    production_requested: Decimal
    production_issued: Decimal
    production_unissued: Decimal


@dataclass(frozen=True)
class Movement:
    movement_id: str
    day: date
    material_code: str
    unit: str
    kind: str
    quantity: Decimal
    balance_after: Decimal
    source_id: str | None


@dataclass(frozen=True)
class Order:
    reference: str
    material_code: str
    ordered_on: date
    expected_on: date
    quantity: Decimal
    supplier_code: str


@dataclass(frozen=True)
class Receipt:
    receipt_id: str
    order_reference: str
    received_on: date
    quantity: Decimal


@dataclass(frozen=True)
class OperationsHistory:
    version: int
    demand: DemandHistory
    plans: tuple[Plan, ...]
    product_service: tuple[ProductService, ...]
    material_days: tuple[MaterialDay, ...]
    movements: tuple[Movement, ...]
    orders: tuple[Order, ...]
    receipts: tuple[Receipt, ...]


def daily_material_scale(catalog: Catalog) -> dict[str, Decimal]:
    """Estimación técnica para generar pedidos con diferentes tamaños."""
    scale = {material.code: ZERO for material in catalog.materials}
    for product in catalog.products:
        for line in product.bom_on(catalog.start_on).lines:
            scale[line.material_code] += 10 * line.quantity
    return scale


def simulate(catalog: Catalog, *, seed: int | None = None) -> OperationsHistory:
    demand = generate_demand(catalog, seed=seed)
    days = tuple(catalog.days())
    materials = {item.code: item for item in sorted(catalog.materials, key=lambda item: item.code)}
    products = {item.code: item for item in catalog.products}
    scale = daily_material_scale(catalog)
    stock = dict.fromkeys(materials, ZERO)
    plans, product_service, material_days = [], [], []
    movements, orders, receipts = [], [], []
    outstanding = dict.fromkeys(materials, ZERO)
    incoming = defaultdict(list)

    def move(day, code, kind, delta, source_id=None):
        if delta == ZERO:
            return
        following = stock[code] + delta
        if following < ZERO:
            raise ValueError(f"Saldo negativo de {code} el {day}")
        stock[code] = following
        movements.append(Movement(f"MOV-{len(movements) + 1:06}", day, code, materials[code].unit,
                                  kind, abs(delta), following, source_id))

    def place_order(day, code):
        expected_on = day + timedelta(days=4 + draw(demand.seed, "order-lead", code, day, 4))
        shortage_case = code == "M18" and day == days[0]
        delay = 5 if shortage_case else draw(demand.seed, "order-delay", code, day, 5)
        received_on = expected_on + timedelta(days=delay)
        quantity = 20 * scale[code]
        reference = f"OC-SIM-{len(orders) + 1:05}"
        supplier_code = f"PROV-SIM-{1 + (int(code[1:]) - 1) // 10:02}"
        orders.append(Order(reference, code, day, expected_on, quantity, supplier_code))
        outstanding[code] = quantity
        if shortage_case or draw(demand.seed, "order-partial", code, day, 4) == 0:
            # 20 × escala admite mitades exactas en todas las unidades del catálogo.
            first_half = quantity / 2
            incoming[received_on].append((code, reference, first_half))
            incoming[received_on + timedelta(days=2)].append((code, reference, quantity - first_half))
        else:
            incoming[received_on].append((code, reference, quantity))

    first_day = days[0]
    explicit_saturday = next(day for day in days if day.weekday() == 5)
    version_change = products["P01"].bom_versions[1].effective_on
    for code in materials:
        # El protector de sobretensión empieza agotado para generar un caso controlado.
        if code != "M18":
            move(first_day, code, "opening", 14 * scale[code])

    for index, day in enumerate(days):
        opening = stock.copy()
        if index == 0:
            # La apertura está registrada como movimiento de ese día.
            opening = dict.fromkeys(materials, ZERO)
        direct_offset = index * len(materials)
        direct_rows = demand.direct_materials[direct_offset:direct_offset + len(materials)]
        direct_served = {}
        for row in direct_rows:
            code = row.material_code
            fulfilled = min(stock[code], row.requested_quantity)
            move(day, code, "direct_out", -fulfilled, f"DIRECT-{day.isoformat()}-{code}")
            direct_served[code] = fulfilled

        production_requested = defaultdict(lambda: ZERO)
        production_issued = defaultdict(lambda: ZERO)
        product_offset = index * len(products)
        for row in demand.products[product_offset:product_offset + len(products)]:
            product = products[row.product_code]
            requested = row.requested_quantity
            can_schedule = day.weekday() < 5 or (day == explicit_saturday and product.code == "P01")
            planned = requested if can_schedule else 0
            created = day
            if product.code == "P01" and day == version_change:
                # Compromiso fijo conocido de antemano. Conserva la BOM anterior al cambio.
                planned, created = 6, day - timedelta(days=1)
            fulfilled, limiting = 0, ()
            if planned > 0:
                bom = product.bom_on(created)
                capacity = {line.material_code: int(stock[line.material_code] // line.quantity)
                            for line in bom.lines}
                fulfilled = min(planned, min(capacity.values()))
                if fulfilled < planned:
                    limiting = tuple(sorted(code for code, limit in capacity.items() if limit == fulfilled))
                plan_id = f"PLAN-{day.isoformat()}-{product.code}"
                plans.append(Plan(plan_id, product.code, bom.number, created, day, planned, fulfilled))
                for line in bom.lines:
                    code = line.material_code
                    issued = fulfilled * line.quantity
                    production_requested[code] += planned * line.quantity
                    production_issued[code] += issued
                    move(day, code, "production_out", -issued, plan_id)
            served = min(requested, fulfilled)
            planned_for_demand = min(requested, planned)
            product_service.append(ProductService(day, product.code, requested, served,
                                                  planned_for_demand - served, requested - planned_for_demand,
                                                  limiting))

        # Las entregas ficticias de este escenario se confirman al final de la jornada.
        for code, reference, quantity in incoming.pop(day, ()):
            receipt_id = f"REC-SIM-{len(receipts) + 1:05}"
            receipts.append(Receipt(receipt_id, reference, day, quantity))
            move(day, code, "receipt_in", quantity, receipt_id)
            outstanding[code] -= quantity
            if len(receipts) == 1:
                move(day, code, "supplier_return", -daily_return_quantity(materials[code].unit), receipt_id)
        if index == 60:
            move(day, "M27", "adjustment_out", -min(stock["M27"], Decimal(2)), "AJ-SIM-01")
        if index == 200:
            move(day, "M27", "adjustment_in", Decimal(3), "AJ-SIM-02")

        for row in direct_rows:
            code = row.material_code
            fulfilled = direct_served[code]
            material_days.append(MaterialDay(day, code, row.unit, opening[code], stock[code],
                row.requested_quantity, fulfilled, row.requested_quantity - fulfilled,
                production_requested[code], production_issued[code],
                production_requested[code] - production_issued[code]))
            if outstanding[code] == ZERO and stock[code] <= 8 * scale[code]:
                place_order(day, code)

    return OperationsHistory(OPERATIONS_VERSION, demand, tuple(plans), tuple(product_service),
                             tuple(material_days), tuple(movements), tuple(orders), tuple(receipts))


def daily_return_quantity(unit: str) -> Decimal:
    return Decimal(1) if unit == "pza" else Decimal("0.100")


def main():
    parser = argparse.ArgumentParser(description="Simula inventario y muestra un resumen del historial.")
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    if args.seed is not None and args.seed < 0:
        parser.error("la semilla debe ser un entero no negativo")
    result = simulate(load_catalog(), seed=args.seed)
    print(f"Simulacion v{result.version} | semilla {result.demand.seed}")
    print(f"{len(result.plans)} planes, {len(result.orders)} pedidos, {len(result.receipts)} recepciones")
    print(f"{len(result.movements)} movimientos de materiales")
    print(f"{sum(row.missing_from_stock > 0 for row in result.product_service)} dias-producto con faltante de material")


if __name__ == "__main__":
    main()
