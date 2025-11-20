from fastapi import APIRouter, Query, HTTPException, Body
from typing import List, Dict, Any, Optional
from pydantic import BaseModel
from utils import (
    load_invoices, load_invoice_line_items, load_vendors, 
    load_contracts, load_pricing_terms, load_sla_terms, load_sla_performance
)
from datetime import datetime, timedelta
from collections import Counter
import re

router = APIRouter()

# Cache data (in production, use Redis or similar)
_data_cache = None

def get_data():
    global _data_cache
    if _data_cache is None:
        _data_cache = {
            'invoices': load_invoices(),
            'line_items': load_invoice_line_items(),
            'vendors': load_vendors(),
            'contracts': load_contracts(),
            'pricing_terms': load_pricing_terms(),
            'sla_terms': load_sla_terms(),
            'sla_performance': load_sla_performance()
        }
    return _data_cache

@router.get("/dashboard")
def get_dashboard():
    """Get monthly dashboard snapshot"""
    data = get_data()
    invoices = data['invoices']
    vendors = data['vendors']
    
    # Use all invoices for dashboard (data may be from future dates)
    current_month_invoices = invoices
    
    # Calculate metrics
    total_invoices = len(current_month_invoices)
    flagged_invoices = [inv for inv in current_month_invoices if inv.get('FlaggedForReview') == True]
    high_risk_invoices = [inv for inv in current_month_invoices if inv.get('RiskLevel') == 'High']
    flagged_count = len(flagged_invoices)
    high_risk_count = len(high_risk_invoices)
    
    # Calculate potential savings
    total_savings = sum(float(inv.get('PotentialSavings', 0) or 0) for inv in current_month_invoices)
    
    # Overdue approvals
    overdue = [inv for inv in current_month_invoices if inv.get('OverdueForApproval') == True]
    overdue_count = len(overdue)
    
    # Top risk vendor
    vendor_risk_count = Counter()
    for inv in current_month_invoices:
        if inv.get('FlaggedForReview') == True:
            vendor_id = inv.get('VendorID', '')
            vendor_risk_count[vendor_id] += 1
    
    top_risk_vendor_id = vendor_risk_count.most_common(1)[0][0] if vendor_risk_count else None
    top_risk_vendor = None
    if top_risk_vendor_id:
        top_risk_vendor = next((v for v in vendors if v.get('VendorID') == top_risk_vendor_id), None)
    
    # Generate FAQ suggestions
    faqs = [
        "Show invoices due this month",
        "Show high-risk invoices",
        f"Show invoices for {top_risk_vendor.get('VendorName', 'top vendor') if top_risk_vendor else 'vendors'}"
    ]
    
    return {
        "total_invoices": total_invoices,
        "flagged_invoices": flagged_count,
        "high_risk_invoices": high_risk_count,
        "potential_savings": round(total_savings, 2),
        "overdue_approvals": overdue_count,
        "top_risk_vendor": {
            "vendor_id": top_risk_vendor.get('VendorID') if top_risk_vendor else None,
            "vendor_name": top_risk_vendor.get('VendorName') if top_risk_vendor else None,
            "risk_count": vendor_risk_count[top_risk_vendor_id] if top_risk_vendor_id else 0
        } if top_risk_vendor else None,
        "faq_suggestions": faqs
    }

@router.get("/invoices")
def get_invoices(
    vendor_id: Optional[str] = None,
    risk_level: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get filtered list of invoices"""
    data = get_data()
    invoices = data['invoices']
    
    # Apply filters
    filtered = invoices
    if vendor_id:
        filtered = [inv for inv in filtered if inv.get('VendorID') == vendor_id]
    if risk_level:
        filtered = [inv for inv in filtered if inv.get('RiskLevel') == risk_level]
    if status:
        filtered = [inv for inv in filtered if inv.get('Status') == status]
    if month:
        filtered = [inv for inv in filtered if inv.get('InvoiceDate', '').startswith(month)]
    
    return {"invoices": filtered, "count": len(filtered)}

class QueryRequest(BaseModel):
    query: str
    history: Optional[List[Dict[str, str]]] = []

@router.post("/query")
def query_view_post(request: QueryRequest):
    """Handle natural language queries using AI"""
    if not request.query:
        return {
            "summary": "Please provide a query.",
            "details": [],
            "invoices": [],
            "references": [],
            "recommendations": []
        }
    
    # Use AI service
    from ai_service import query_with_ai
    return query_with_ai(request.query, request.history)

@router.get("/query")
def query_view_get(q: str = Query(..., description="Natural language query")):
    """Handle natural language queries using AI (GET for backward compatibility)"""
    from ai_service import query_with_ai
    return query_with_ai(q, None)
    """Handle natural language queries with advanced pattern matching"""
    data = get_data()
    invoices = data['invoices']
    vendors = data['vendors']
    contracts = data['contracts']
    line_items = data['line_items']
    pricing_terms = data['pricing_terms']
    
    q_lower = q.lower()
    results = []
    summary = ""
    details = []
    references = []
    recommendations = []
    
    # Pattern 1: Overbilling queries
    if any(word in q_lower for word in ['overbill', 'over-bill', 'over charge', 'overcharge', 'over billing', 'rate above', 'exceed', 'exceeding']):
        # Find invoices with overbilling
        overbilling_invoices = []
        for inv in invoices:
            inv_id = inv.get('InvoiceID')
            inv_line_items = [li for li in line_items if li.get('InvoiceID') == inv_id]
            has_overbilling = any(
                li.get('DiscrepancyType') == 'Rate above contract' or 
                float(li.get('PriceVariancePercent', 0) or 0) > 0
                for li in inv_line_items
            )
            if has_overbilling:
                overbilling_invoices.append(inv)
        
        results = overbilling_invoices
        total_overbilling = sum(float(inv.get('PotentialSavings', 0) or 0) for inv in overbilling_invoices)
        summary = f"Found {len(overbilling_invoices)} invoices with overbilling issues. Total potential savings: ${total_overbilling:.2f}."
        details = [
            f"{inv.get('InvoiceID')} - {inv.get('VendorName')} - Overbilling: ${inv.get('PotentialSavings', 0):.2f} - Status: {inv.get('Status')}"
            for inv in sorted(overbilling_invoices, key=lambda x: float(x.get('PotentialSavings', 0) or 0), reverse=True)[:15]
        ]
        recommendations.append("Review these invoices and consider disputing the overbilled amounts.")
        recommendations.append("Check contract pricing terms against invoiced rates.")
    
    # Pattern 2: SLA breach queries
    elif any(word in q_lower for word in ['sla', 'service level', 'breach', 'violation', 'credit', 'performance']):
        sla_performance = data['sla_performance']
        breached_contracts = [sp for sp in sla_performance if sp.get('Breached') == True]
        contract_ids = list(set([sp.get('ContractID') for sp in breached_contracts]))
        sla_invoices = [inv for inv in invoices if inv.get('ContractID') in contract_ids]
        
        results = sla_invoices
        total_credits = sum(float(sp.get('CalculatedCreditAmt', 0) or 0) for sp in breached_contracts)
        summary = f"Found {len(sla_invoices)} invoices from contracts with SLA breaches. Total credit amount: ${total_credits:.2f}."
        details = [
            f"{inv.get('InvoiceID')} - {inv.get('VendorName')} - Contract: {inv.get('ContractID')} - Status: {inv.get('Status')}"
            for inv in sla_invoices[:15]
        ]
        recommendations.append(f"Request SLA credits totaling ${total_credits:.2f} for breached contracts.")
    
    # Pattern 3: Due date queries
    elif any(word in q_lower for word in ['due', 'overdue', 'payment due', 'past due']):
        now = datetime.now()
        if "this month" in q_lower or "current month" in q_lower:
            current_month = now.strftime('%Y-%m')
            due_invoices = [inv for inv in invoices if inv.get('DueDate', '').startswith(current_month)]
        elif "overdue" in q_lower or "past due" in q_lower:
            due_invoices = []
            for inv in invoices:
                try:
                    due_date = datetime.strptime(inv.get('DueDate', ''), '%Y-%m-%d')
                    if due_date < now:
                        due_invoices.append(inv)
                except:
                    continue
        else:
            # All due invoices
            due_invoices = [inv for inv in invoices if inv.get('DueDate')]
        
        results = due_invoices
        summary = f"Found {len(due_invoices)} invoices matching your due date query."
        details = [
            f"{inv.get('InvoiceID')} - {inv.get('VendorName')} - Due: {inv.get('DueDate')} - Amount: ${inv.get('TotalAmount', 0):.2f} - Status: {inv.get('Status')}"
            for inv in sorted(due_invoices, key=lambda x: x.get('DueDate', ''))[:15]
        ]
    
    # Pattern 4: Vendor queries
    elif "vendor" in q_lower:
        vendor_match = re.search(r'vendor\s+(\d+|[\w\s]+)', q_lower)
        if vendor_match:
            vendor_term = vendor_match.group(1).strip()
            vendor_invoices = []
            for inv in invoices:
                if vendor_term in inv.get('VendorName', '').lower() or vendor_term in inv.get('VendorID', '').lower():
                    vendor_invoices.append(inv)
            results = vendor_invoices
            summary = f"Found {len(vendor_invoices)} invoices for vendor matching '{vendor_term}'."
            details = [
                f"{inv.get('InvoiceID')} - Date: {inv.get('InvoiceDate')} - Amount: ${inv.get('TotalAmount', 0):.2f} - Risk: {inv.get('RiskLevel')} - Status: {inv.get('Status')}"
                for inv in vendor_invoices[:15]
            ]
        else:
            # List all vendors with invoice counts
            vendor_counts = Counter([inv.get('VendorID') for inv in invoices])
            summary = f"Found invoices from {len(vendor_counts)} vendors."
            details = [f"Vendor {vid}: {count} invoices" for vid, count in vendor_counts.most_common(10)]
    
    # Pattern 5: Risk level queries
    elif any(word in q_lower for word in ['high risk', 'flagged', 'risk', 'problem', 'issue', 'discrepancy']):
        if "high" in q_lower:
            high_risk = [inv for inv in invoices if inv.get('RiskLevel') == 'High' or inv.get('FlaggedForReview') == True]
            results = high_risk
            summary = f"Found {len(high_risk)} high-risk or flagged invoices."
        elif "medium" in q_lower:
            medium_risk = [inv for inv in invoices if inv.get('RiskLevel') == 'Medium']
            results = medium_risk
            summary = f"Found {len(medium_risk)} medium-risk invoices."
        else:
            flagged = [inv for inv in invoices if inv.get('FlaggedForReview') == True]
            results = flagged
            summary = f"Found {len(flagged)} flagged invoices requiring review."
        
        details = [
            f"{inv.get('InvoiceID')} - {inv.get('VendorName')} - Risk: {inv.get('RiskLevel')} - Savings: ${inv.get('PotentialSavings', 0):.2f} - Status: {inv.get('Status')}"
            for inv in results[:15]
        ]
    
    # Pattern 6: Specific invoice ID
    elif "inv-" in q_lower or (re.search(r'inv[\s-]?[\d]+', q_lower, re.IGNORECASE)):
        inv_match = re.search(r'inv-?[\d]+', q_lower, re.IGNORECASE)
        if inv_match:
            inv_id = inv_match.group(0).upper().replace('INV', 'INV-')
            inv = next((i for i in invoices if i.get('InvoiceID') == inv_id), None)
            if inv:
                results = [inv]
                summary = f"Found invoice {inv_id}."
                details = [
                    f"Invoice: {inv.get('InvoiceID')}",
                    f"Vendor: {inv.get('VendorName')}",
                    f"Amount: ${inv.get('TotalAmount', 0):.2f}",
                    f"Date: {inv.get('InvoiceDate')}",
                    f"Status: {inv.get('Status')}",
                    f"Risk: {inv.get('RiskLevel')}",
                    f"Potential Savings: ${inv.get('PotentialSavings', 0):.2f}"
                ]
            else:
                summary = f"Invoice {inv_id} not found."
                details = []
    
    # Pattern 7: Savings queries
    elif any(word in q_lower for word in ['savings', 'save', 'potential', 'dispute', 'refund']):
        savings_invoices = [inv for inv in invoices if float(inv.get('PotentialSavings', 0) or 0) > 0]
        savings_invoices = sorted(savings_invoices, key=lambda x: float(x.get('PotentialSavings', 0) or 0), reverse=True)
        results = savings_invoices
        total_savings = sum(float(inv.get('PotentialSavings', 0) or 0) for inv in savings_invoices)
        summary = f"Found {len(savings_invoices)} invoices with potential savings totaling ${total_savings:.2f}."
        details = [
            f"{inv.get('InvoiceID')} - {inv.get('VendorName')} - Potential Savings: ${inv.get('PotentialSavings', 0):.2f} - Status: {inv.get('Status')}"
            for inv in savings_invoices[:15]
        ]
        recommendations.append("Consider disputing these invoices to recover the overbilled amounts.")
    
    # Pattern 8: Status queries
    elif any(word in q_lower for word in ['pending', 'disputed', 'resolved', 'approved', 'auto approved']):
        status_map = {
            'pending': 'Pending review',
            'disputed': 'Disputed',
            'resolved': 'Resolved',
            'approved': 'Auto approved'
        }
        target_status = None
        for key, value in status_map.items():
            if key in q_lower:
                target_status = value
                break
        
        if target_status:
            status_invoices = [inv for inv in invoices if inv.get('Status') == target_status]
            results = status_invoices
            summary = f"Found {len(status_invoices)} invoices with status '{target_status}'."
            details = [
                f"{inv.get('InvoiceID')} - {inv.get('VendorName')} - Amount: ${inv.get('TotalAmount', 0):.2f} - Date: {inv.get('InvoiceDate')}"
                for inv in status_invoices[:15]
            ]
    
    # Pattern 9: Contract queries
    elif "contract" in q_lower:
        contract_match = re.search(r'contract\s+([cC]\d+)', q_lower)
        if contract_match:
            contract_id = contract_match.group(1).upper()
            contract_invoices = [inv for inv in invoices if inv.get('ContractID') == contract_id]
            results = contract_invoices
            summary = f"Found {len(contract_invoices)} invoices for contract {contract_id}."
            details = [
                f"{inv.get('InvoiceID')} - {inv.get('VendorName')} - Amount: ${inv.get('TotalAmount', 0):.2f} - Status: {inv.get('Status')}"
                for inv in contract_invoices[:15]
            ]
    
    # Default: General search
    else:
        matching = []
        search_terms = q_lower.split()
        for inv in invoices:
            inv_text = f"{inv.get('InvoiceID')} {inv.get('VendorName')} {inv.get('Notes', '')} {inv.get('Status')}".lower()
            if any(term in inv_text for term in search_terms):
                matching.append(inv)
        
        results = matching
        summary = f"Found {len(matching)} invoices matching your query."
        details = [
            f"{inv.get('InvoiceID')} - {inv.get('VendorName')} - Amount: ${inv.get('TotalAmount', 0):.2f} - Status: {inv.get('Status')}"
            for inv in matching[:15]
        ]
    
    return {
        "summary": summary,
        "details": details,
        "invoices": results[:50],  # Limit results
        "references": references,
        "recommendations": recommendations
    }

@router.get("/invoice/{invoice_id}")
def get_invoice(invoice_id: str):
    """Get detailed invoice analysis with contract context"""
    data = get_data()
    invoices = data['invoices']
    line_items = data['line_items']
    contracts = data['contracts']
    pricing_terms = data['pricing_terms']
    sla_terms = data['sla_terms']
    sla_performance = data['sla_performance']
    
    # Find invoice
    invoice = next((inv for inv in invoices if inv.get('InvoiceID') == invoice_id.upper()), None)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    # Get line items
    invoice_line_items = [li for li in line_items if li.get('InvoiceID') == invoice_id.upper()]
    
    # Get contract
    contract_id = invoice.get('ContractID')
    contract = next((c for c in contracts if c.get('ContractID') == contract_id), None) if contract_id else None
    
    # Get pricing terms for contract
    contract_pricing = [pt for pt in pricing_terms if pt.get('ContractID') == contract_id] if contract_id else []
    
    # Analyze overbilling
    overbilling_details = []
    total_overbilling = 0.0
    
    for li in invoice_line_items:
        if li.get('DiscrepancyType') == 'Rate above contract':
            billed_price = float(li.get('BilledUnitPrice', 0) or 0)
            contract_price = float(li.get('ContractUnitPrice', 0) or 0)
            variance = float(li.get('PriceVariancePercent', 0) or 0)
            overbilling = float(li.get('BilledAmount', 0) or 0) - (float(li.get('Quantity', 0) or 0) * contract_price)
            
            if overbilling > 0:
                total_overbilling += overbilling
                clause_ref = li.get('RelatedClauseRef', 'N/A')
                overbilling_details.append({
                    "line_item_id": li.get('LineItemID'),
                    "description": li.get('Description'),
                    "billed_price": billed_price,
                    "contract_price": contract_price,
                    "variance_percent": variance,
                    "overbilling_amount": round(overbilling, 2),
                    "clause_reference": clause_ref
                })
    
    # Get SLA breaches
    sla_breaches = []
    if contract_id:
        contract_sla_perf = [sp for sp in sla_performance if sp.get('ContractID') == contract_id and sp.get('Breached') == True]
        for breach in contract_sla_perf:
            sla_id = breach.get('SLAID')
            sla_term = next((st for st in sla_terms if st.get('SLAID') == sla_id), None)
            if sla_term:
                sla_breaches.append({
                    "sla_id": sla_id,
                    "metric_name": sla_term.get('MetricName'),
                    "target": sla_term.get('MetricTarget'),
                    "actual": breach.get('ActualMetricValue'),
                    "credit_amount": breach.get('CalculatedCreditAmt'),
                    "clause_reference": sla_term.get('ClauseReference'),
                    "period": f"{breach.get('PeriodStart')} to {breach.get('PeriodEnd')}"
                })
    
    # Generate recommendations
    recommendations = []
    if total_overbilling > 0:
        recommendations.append(f"Dispute overbilling of ${round(total_overbilling, 2)} across {len(overbilling_details)} line items.")
    if sla_breaches:
        total_credits = sum(float(b.get('credit_amount', 0) or 0) for b in sla_breaches)
        recommendations.append(f"Request SLA credit of ${round(total_credits, 2)} for {len(sla_breaches)} breach(es).")
    if invoice.get('Status') == 'Pending review':
        recommendations.append("Invoice requires manual review before approval.")
    
    return {
        "invoice": invoice,
        "line_items": invoice_line_items,
        "contract": contract,
        "overbilling_analysis": {
            "total_overbilling": round(total_overbilling, 2),
            "details": overbilling_details
        },
        "sla_breaches": sla_breaches,
        "recommendations": recommendations,
        "clause_references": list(set([d.get('clause_reference') for d in overbilling_details] + [b.get('clause_reference') for b in sla_breaches]))
    }

@router.get("/dispute_email/{invoice_id}")
def get_dispute_email(invoice_id: str):
    """Generate dispute email draft for an invoice"""
    data = get_data()
    invoices = data['invoices']
    line_items = data['line_items']
    
    invoice = next((inv for inv in invoices if inv.get('InvoiceID') == invoice_id.upper()), None)
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")
    
    invoice_line_items = [li for li in line_items if li.get('InvoiceID') == invoice_id.upper()]
    overbilling_items = [li for li in invoice_line_items if li.get('DiscrepancyType') == 'Rate above contract']
    
    # Build email
    vendor_name = invoice.get('VendorName', 'Vendor')
    contract_id = invoice.get('ContractID', 'N/A')
    
    email_subject = f"Dispute: Invoice {invoice_id} - Rate Above Contract Terms"
    
    email_body = f"""Dear {vendor_name} Team,

I am writing to dispute Invoice {invoice_id} dated {invoice.get('InvoiceDate', 'N/A')} in the amount of ${invoice.get('TotalAmount', 0)}.

We have identified discrepancies between the invoiced rates and the agreed contract terms (Contract {contract_id}):

"""
    
    for li in overbilling_items[:5]:  # Limit to top 5 items
        clause_ref = li.get('RelatedClauseRef', 'N/A')
        email_body += f"- {li.get('Description')}: Billed at ${li.get('BilledUnitPrice')}/{li.get('UnitOfMeasure')}, but contract rate is ${li.get('ContractUnitPrice')}/{li.get('UnitOfMeasure')} (Reference: {clause_ref})\n"
    
    email_body += f"""
Total overbilling identified: ${invoice.get('PotentialSavings', 0)}

Please review and provide a corrected invoice, or contact us to discuss.

Best regards,
Finance Team
"""
    
    return {
        "invoice_id": invoice_id,
        "vendor_name": vendor_name,
        "contract_id": contract_id,
        "subject": email_subject,
        "body": email_body
    }
