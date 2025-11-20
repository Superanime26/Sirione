import pandas as pd
import os
import json
from typing import List, Dict, Any, Optional
from models import Invoice, InvoiceLineItem, Vendor, Contract, PricingTerm, SLATerm, SLAPerformance
from datetime import datetime, timedelta
from collections import Counter

# Get the base directory (parent of backend)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, 'database', 'tables')

def load_invoices() -> List[Dict[str, Any]]:
    path = os.path.join(DATA_DIR, 'Invoices.csv')
    df = pd.read_csv(path)
    return df.to_dict(orient='records')

def load_invoice_line_items() -> List[Dict[str, Any]]:
    path = os.path.join(DATA_DIR, 'InvoiceLineItems.csv')
    df = pd.read_csv(path)
    return df.to_dict(orient='records')

def load_vendors() -> List[Dict[str, Any]]:
    path = os.path.join(DATA_DIR, 'Vendors.csv')
    df = pd.read_csv(path)
    return df.to_dict(orient='records')

def load_contracts() -> List[Dict[str, Any]]:
    path = os.path.join(DATA_DIR, 'Contracts.csv')
    df = pd.read_csv(path)
    return df.to_dict(orient='records')

def load_pricing_terms() -> List[Dict[str, Any]]:
    path = os.path.join(DATA_DIR, 'ContractPricingTerms.csv')
    df = pd.read_csv(path)
    return df.to_dict(orient='records')

def load_sla_terms() -> List[Dict[str, Any]]:
    path = os.path.join(DATA_DIR, 'SLATerms.csv')
    df = pd.read_csv(path)
    return df.to_dict(orient='records')

def load_sla_performance() -> List[Dict[str, Any]]:
    path = os.path.join(DATA_DIR, 'SLAPerformance.csv')
    df = pd.read_csv(path)
    return df.to_dict(orient='records')

def get_data_summary() -> str:
    """Get a comprehensive summary of all data for AI context"""
    data = {
        'invoices': load_invoices(),
        'line_items': load_invoice_line_items(),
        'vendors': load_vendors(),
        'contracts': load_contracts(),
        'pricing_terms': load_pricing_terms(),
        'sla_terms': load_sla_terms(),
        'sla_performance': load_sla_performance()
    }
    
    summary = f"""You are an Invoice Contract Copilot AI assistant. You help finance and compliance teams understand invoices in the context of their contracts.

DATABASE SUMMARY:
- Total Invoices: {len(data['invoices'])}
- Total Line Items: {len(data['line_items'])}
- Total Vendors: {len(data['vendors'])}
- Total Contracts: {len(data['contracts'])}

KEY METRICS:
"""
    
    # Calculate key metrics
    invoices = data['invoices']
    flagged = sum(1 for inv in invoices if inv.get('FlaggedForReview') == True)
    total_savings = sum(float(inv.get('PotentialSavings', 0) or 0) for inv in invoices)
    overdue = sum(1 for inv in invoices if inv.get('OverdueForApproval') == True)
    
    summary += f"- Flagged Invoices: {flagged}\n"
    summary += f"- Total Potential Savings: ${total_savings:.2f}\n"
    summary += f"- Overdue Approvals: {overdue}\n\n"
    
    # Top overbilled invoices
    overbilled = sorted(
        [inv for inv in invoices if float(inv.get('PotentialSavings', 0) or 0) > 0],
        key=lambda x: float(x.get('PotentialSavings', 0) or 0),
        reverse=True
    )[:10]
    
    if overbilled:
        summary += "TOP OVERBILLED INVOICES:\n"
        for i, inv in enumerate(overbilled, 1):
            summary += f"{i}. {inv.get('InvoiceID')} - {inv.get('VendorName')} - ${inv.get('PotentialSavings', 0):.2f}\n"
        summary += "\n"
    
    # SLA breaches
    sla_breaches = [sp for sp in data['sla_performance'] if sp.get('Breached') == True]
    if sla_breaches:
        summary += f"SLA BREACHES: {len(sla_breaches)} breach records found\n\n"
    
    summary += """
DATA STRUCTURE:
- Invoices: InvoiceID, VendorID, VendorName, ContractID, InvoiceDate, DueDate, TotalAmount, RiskLevel, FlaggedForReview, PotentialSavings, Status, OverdueForApproval, Notes
- Line Items: InvoiceID, LineItemID, Description, ServiceCategory, Quantity, BilledUnitPrice, ContractUnitPrice, PriceVariancePercent, DiscrepancyType, RelatedClauseRef
- Contracts: ContractID, ContractName, VendorID, StartDate, EndDate, TotalContractValue, Status
- Pricing Terms: ContractID, ServiceCategory, BaseUnitPrice, UpliftCapPercent, ClauseReference
- SLA Terms: ContractID, MetricName, MetricTarget, CreditRule, ClauseReference
- SLA Performance: ContractID, ActualMetricValue, Breached, CalculatedCreditAmt

INSTRUCTIONS:
1. Answer questions about invoices, vendors, contracts, overbilling, SLA breaches
2. When asked about specific invoices, provide InvoiceID, VendorName, Amount, and key details
3. For ranking questions (e.g., "third most overbilled"), provide the exact ranking
4. Always reference contract clauses when discussing pricing or SLA issues
5. Be conversational and helpful
6. If you need specific data, ask the system to query it
"""
    
    return summary

def prepare_data_for_ai(query: str) -> Dict[str, Any]:
    """Prepare relevant data context for AI based on query"""
    data = {
        'invoices': load_invoices(),
        'line_items': load_invoice_line_items(),
        'vendors': load_vendors(),
        'contracts': load_contracts(),
        'pricing_terms': load_pricing_terms(),
        'sla_terms': load_sla_terms(),
        'sla_performance': load_sla_performance()
    }
    
    query_lower = query.lower()
    
    # Smart data filtering based on query
    context = {
        'summary': get_data_summary(),
        'relevant_invoices': [],
        'relevant_line_items': [],
        'relevant_contracts': []
    }
    
    # If query mentions overbilling, include overbilled invoices
    if any(word in query_lower for word in ['overbill', 'over-bill', 'over charge', 'overcharge', 'savings', 'dispute']):
        overbilled = sorted(
            [inv for inv in data['invoices'] if float(inv.get('PotentialSavings', 0) or 0) > 0],
            key=lambda x: float(x.get('PotentialSavings', 0) or 0),
            reverse=True
        )
        context['relevant_invoices'] = overbilled[:20]  # Top 20 for context
    
    # If query mentions specific invoice
    import re
    inv_match = re.search(r'inv-?[\d]+', query_lower, re.IGNORECASE)
    if inv_match:
        inv_id = inv_match.group(0).upper().replace('INV', 'INV-')
        inv = next((i for i in data['invoices'] if i.get('InvoiceID') == inv_id), None)
        if inv:
            context['relevant_invoices'] = [inv]
            context['relevant_line_items'] = [li for li in data['line_items'] if li.get('InvoiceID') == inv_id]
    
    # If query mentions vendor
    if 'vendor' in query_lower:
        vendor_match = re.search(r'vendor\s+(\d+|[\w\s]+)', query_lower)
        if vendor_match:
            vendor_term = vendor_match.group(1).strip()
            vendor_invoices = [inv for inv in data['invoices'] 
                             if vendor_term in inv.get('VendorName', '').lower() 
                             or vendor_term in inv.get('VendorID', '').lower()]
            context['relevant_invoices'] = vendor_invoices[:20]
    
    # If no specific filter, include recent/flagged invoices for context
    if not context['relevant_invoices']:
        flagged = [inv for inv in data['invoices'] if inv.get('FlaggedForReview') == True]
        context['relevant_invoices'] = flagged[:15]
    
    return context
