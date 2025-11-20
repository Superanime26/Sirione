import os
import json
from typing import Dict, Any, Optional
from utils import prepare_data_for_ai, get_data_summary

# Load environment variables
try:
    from dotenv import load_dotenv
    import pathlib
    # Load .env from the backend directory
    env_path = pathlib.Path(__file__).parent / '.env'
    load_dotenv(dotenv_path=env_path)
except ImportError:
    pass  # dotenv not required
except Exception as e:
    print(f"Warning: Could not load .env file: {e}")

# Try to import OpenAI, fallback to mock if not available
try:
    import openai
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False
    print("Warning: OpenAI not installed. Install with: pip install openai")

def query_with_ai(user_query: str, conversation_history: Optional[list] = None) -> Dict[str, Any]:
    """
    Query the AI with user's question and data context.
    Returns structured response with summary, details, invoices, recommendations.
    """
    if not OPENAI_AVAILABLE:
        # Fallback to basic response if OpenAI not available
        return {
            "summary": "AI service not configured. Please install OpenAI: pip install openai",
            "details": [],
            "invoices": [],
            "references": [],
            "recommendations": []
        }
    
    # Get API key from environment
    api_key = os.getenv('OPENAI_API_KEY')
    if not api_key or api_key.strip() == '':
        return {
            "summary": "OpenAI API key not configured. Please add your API key to /Users/ishan/serione/backend/.env file. Format: OPENAI_API_KEY=sk-your-key-here",
            "details": ["The .env file exists but the API key is empty. Please edit the file and add your key after the = sign."],
            "invoices": [],
            "references": [],
            "recommendations": []
        }
    
    # Prepare data context
    data_context = prepare_data_for_ai(user_query)
    
    # Build system prompt
    system_prompt = f"""You are an Invoice Contract Copilot AI assistant. You help finance and compliance teams understand invoices in the context of their contracts.

{data_context['summary']}

IMPORTANT RULES:
1. Answer questions accurately based on the provided data
2. For ranking questions (e.g., "third most overbilled"), provide the EXACT item at that position
3. Always include InvoiceID, VendorName, Amount, and key metrics in your responses
4. Reference contract clauses when discussing pricing or SLA issues
5. Be conversational, clear, and helpful
6. If asked about specific invoices, provide detailed information
7. Format numbers as currency (e.g., $123.45)
8. When listing invoices, include: InvoiceID, VendorName, Amount, RiskLevel, Status, PotentialSavings

RESPONSE FORMAT:
Provide a clear, conversational answer. Include specific invoice IDs and amounts when relevant.
"""
    
    # Build user message with data context
    user_message = f"""User Question: {user_query}

RELEVANT DATA:
"""
    
    if data_context['relevant_invoices']:
        user_message += f"\nRelevant Invoices ({len(data_context['relevant_invoices'])}):\n"
        for inv in data_context['relevant_invoices'][:15]:  # Limit to 15 for context
            user_message += f"- {inv.get('InvoiceID')}: {inv.get('VendorName')}, ${inv.get('TotalAmount', 0):.2f}, "
            user_message += f"Risk: {inv.get('RiskLevel')}, Savings: ${inv.get('PotentialSavings', 0):.2f}, "
            user_message += f"Status: {inv.get('Status')}\n"
    
    if data_context['relevant_line_items']:
        user_message += f"\nRelevant Line Items ({len(data_context['relevant_line_items'])}):\n"
        for li in data_context['relevant_line_items'][:10]:
            user_message += f"- {li.get('LineItemID')}: {li.get('Description')}, "
            user_message += f"Billed: ${li.get('BilledUnitPrice', 0):.2f}, Contract: ${li.get('ContractUnitPrice', 0):.2f}, "
            user_message += f"Variance: {li.get('PriceVariancePercent', 0):.1f}%\n"
    
    # Build conversation messages
    messages = [{"role": "system", "content": system_prompt}]
    
    # Add conversation history if provided
    if conversation_history:
        for msg in conversation_history[-5:]:  # Last 5 messages for context
            messages.append({
                "role": msg.get('role', 'user'),
                "content": msg.get('content', '')
            })
    
    messages.append({"role": "user", "content": user_message})
    
    try:
        # Call OpenAI API
        client = openai.OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model="gpt-4o-mini",  # Using cheaper model, can switch to gpt-4 for better results
            messages=messages,
            temperature=0.3,  # Lower temperature for more factual responses
            max_tokens=1000
        )
        
        ai_response = response.choices[0].message.content
        
        # Extract invoices mentioned in response
        import re
        invoice_ids = re.findall(r'INV-[\d]+', ai_response, re.IGNORECASE)
        
        # Get full invoice data for mentioned invoices
        from utils import load_invoices
        all_invoices = load_invoices()
        mentioned_invoices = [
            inv for inv in all_invoices 
            if inv.get('InvoiceID') in [id.upper() for id in invoice_ids]
        ]
        
        # Parse response into structured format
        return {
            "summary": ai_response,
            "details": [ai_response],  # Full response as detail
            "invoices": mentioned_invoices,
            "references": [],
            "recommendations": []
        }
        
    except Exception as e:
        return {
            "summary": f"Error querying AI: {str(e)}",
            "details": [],
            "invoices": [],
            "references": [],
            "recommendations": []
        }

