"""Run a small, auditable invoice-processing workload.

This demo uses only the local SoftwareWorkbench kernel. It validates invoices,
calculates totals, applies an approval threshold, and emits an HTML analytics
dashboard under ``build/invoice-analytics.html``.
"""

from __future__ import annotations

from collections import Counter
from html import escape
import json
from pathlib import Path
import time

from softwareworkbench.runtime import Decision, EventLog
from softwareworkbench.tools import ToolSpec
from softwareworkbench.workbench import SoftwareWorkbench


INVOICES = (
    {"invoice_id": "INV-001", "vendor": "Northwind", "quantity": 4, "unit_price": 125.00, "tax_rate": 0.18},
    {"invoice_id": "INV-002", "vendor": "Contoso", "quantity": 2, "unit_price": 2400.00, "tax_rate": 0.18},
    {"invoice_id": "INV-003", "vendor": "Adventure Works", "quantity": 8, "unit_price": 75.50, "tax_rate": 0.05},
    {"invoice_id": "INV-004", "vendor": "Fabrikam", "quantity": 0, "unit_price": 90.00, "tax_rate": 0.18},
)


class InvoicePolicy:
    """A deterministic decision authority for the invoice workflow."""

    def decide(self, state):
        facts = state.facts
        invoice = facts["invoice"]
        stage = facts.get("output", {}).get("stage")
        if stage is None:
            return Decision("tool", {"name": "invoice.validate", "arguments": invoice},
                            "Validate required invoice fields.", "invoice-policy-v1")
        if stage == "validated" and not facts["output"]["valid"]:
            return Decision("implement", {"invoice_id": invoice["invoice_id"], "status": "rejected", "reason": "validation_failed"},
                            "Reject invoices that fail validation.", "invoice-policy-v1")
        if stage == "validated":
            return Decision("tool", {"name": "invoice.calculate", "arguments": invoice},
                            "Calculate subtotal, tax, and total.", "invoice-policy-v1")
        if stage == "calculated":
            return Decision("tool", {"name": "invoice.approve", "arguments": {
                "total": facts["output"]["total"], "threshold": 5000.0,
            }}, "Apply the approval threshold.", "invoice-policy-v1")
        return Decision("implement", {
            "invoice_id": invoice["invoice_id"],
            "status": facts["output"]["status"],
            "total": facts["output"].get("total", 0),
            "approval_reason": facts["output"]["reason"],
        }, "Produce the auditable invoice outcome.", "invoice-policy-v1")


class InvoiceProvider:
    provider_name = "local-invoice-provider"

    def __init__(self):
        self.failed_once = set()

    def implement(self, decision):
        invoice_id = decision.arguments.get("invoice_id")
        # Demonstrate bounded self-healing on one transient implementation error.
        if decision.arguments.get("status") == "approved" and invoice_id == "INV-003" and invoice_id not in self.failed_once:
            self.failed_once.add(invoice_id)
            raise RuntimeError("simulated transient ERP timeout")
        return {"outcome": decision.arguments}


def build_workbench(provider):
    workbench = SoftwareWorkbench(
        provider,
        engine=InvoicePolicy(),
        log=EventLog(),
        model_name="local-invoice-demo",
        policy_version="invoice-policy-v1",
        enforce_policy_version=True,
        allowed_tools=("invoice.approve", "invoice.calculate", "invoice.validate"),
        max_attempts=3,
        include_semantic_tools=False,
    )
    workbench.register_tool(ToolSpec(
        "invoice.validate", "Validate invoice fields.",
        {"type": "object", "properties": {
            "invoice_id": {"type": "string"}, "vendor": {"type": "string"},
            "quantity": {"type": "integer"}, "unit_price": {"type": "number"},
            "tax_rate": {"type": "number"},
        }, "required": ["invoice_id", "vendor", "quantity", "unit_price", "tax_rate"]},
        lambda item: {"stage": "validated", "valid": item["quantity"] > 0 and item["unit_price"] >= 0 and 0 <= item["tax_rate"] <= 1,
                      "reason": "ok" if item["quantity"] > 0 else "quantity must be positive"},
    ))
    workbench.register_tool(ToolSpec(
        "invoice.calculate", "Calculate invoice totals.",
        {"type": "object", "properties": {
            "invoice_id": {"type": "string"}, "vendor": {"type": "string"},
            "quantity": {"type": "integer"}, "unit_price": {"type": "number"},
            "tax_rate": {"type": "number"},
        }, "required": ["invoice_id", "vendor", "quantity", "unit_price", "tax_rate"]},
        lambda item: {"stage": "calculated", "subtotal": round(item["quantity"] * item["unit_price"], 2),
                      "tax": round(item["quantity"] * item["unit_price"] * item["tax_rate"], 2),
                      "total": round(item["quantity"] * item["unit_price"] * (1 + item["tax_rate"]), 2)},
    ))
    workbench.register_tool(ToolSpec(
        "invoice.approve", "Apply invoice approval threshold.",
        {"type": "object", "properties": {"total": {"type": "number"}, "threshold": {"type": "number"}},
         "required": ["total", "threshold"]},
        lambda item: {"stage": "approved", "total": item["total"], "status": "approved" if item["total"] <= item["threshold"] else "needs_review",
                      "reason": "within threshold" if item["total"] <= item["threshold"] else "above threshold"},
    ))
    return workbench


def dashboard(analytics, reports):
    rows = "".join(
        f"<tr><td>{escape(row['invoice_id'])}</td><td>{escape(row['vendor'])}</td>"
        f"<td>{escape(row['status'])}</td><td>{row['total']}</td><td>{row['attempts']}</td>"
        f"<td>{row['duration_ms']:.3f}</td><td>{row['events']}</td></tr>"
        for row in reports
    )
    return f"""<!doctype html><meta charset='utf-8'><link rel='icon' href='data:,'><title>SoftwareWorkbench Invoice Analytics</title>
<style>body{{font:16px system-ui;max-width:1100px;margin:40px auto;color:#172033}} .cards{{display:flex;gap:12px;flex-wrap:wrap}} .card{{background:#eef3ff;padding:16px 20px;border-radius:12px;min-width:150px}} table{{border-collapse:collapse;width:100%;margin-top:24px}} th,td{{border-bottom:1px solid #d9deea;padding:10px;text-align:left}} th{{background:#f5f7fb}}</style>
<h1>SoftwareWorkbench invoice workflow</h1><p>Local deterministic workload with tool authorization, event logging, replay, and bounded repair.</p>
<div class='cards'>{''.join(f"<div class='card'><b>{escape(str(k))}</b><br>{escape(str(v))}</div>" for k,v in analytics.items())}</div>
<table><tr><th>Invoice</th><th>Vendor</th><th>Outcome</th><th>Total</th><th>Attempts</th><th>Runtime ms</th><th>Events</th></tr>{rows}</table>"""


def main():
    reports = []
    all_events = []
    for invoice in INVOICES:
        provider = InvoiceProvider()
        workbench = build_workbench(provider)
        start = time.perf_counter_ns()
        state = workbench.run("Process invoice", initial_facts={"invoice": invoice})
        duration_ms = (time.perf_counter_ns() - start) / 1_000_000
        events = workbench.log.all()
        all_events.extend(events)
        outcome = state.facts.get("outcome", {})
        reports.append({"invoice_id": invoice["invoice_id"], "vendor": invoice["vendor"],
                        "status": outcome.get("status", "failed"), "total": outcome.get("total", 0),
                        "attempts": 1 + sum(e.kind == "run.repair_requested" for e in events),
                        "duration_ms": duration_ms, "events": len(events),
                        "completed": state.completed,
                        "replayed": workbench.replay().facts.get("outcome") == state.facts.get("outcome")})

    kinds = Counter(event.kind for event in all_events)
    analytics = {
        "Invoices": len(reports),
        "Completed": sum(row["completed"] for row in reports),
        "Approved": sum(row["status"] == "approved" for row in reports),
        "Needs review": sum(row["status"] == "needs_review" for row in reports),
        "Rejected": sum(row["status"] == "rejected" for row in reports),
        "Repairs": kinds["run.repair_requested"],
        "Events": len(all_events),
        "Mean ms": round(sum(row["duration_ms"] for row in reports) / len(reports), 3),
    }
    root = Path(__file__).resolve().parents[1]
    output = root / "build" / "invoice-analytics.html"
    output.write_text(dashboard(analytics, reports), encoding="utf-8")
    (root / "build" / "invoice-analytics.json").write_text(
        json.dumps({"analytics": analytics, "reports": reports, "event_counts": kinds}, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({"analytics": analytics, "reports": reports, "dashboard": str(output)}, indent=2))


if __name__ == "__main__":
    main()
