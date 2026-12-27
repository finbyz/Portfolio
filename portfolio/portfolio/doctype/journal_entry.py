import frappe
from frappe.utils import flt, cint, get_url_to_form
from frappe import _
def on_cancel(self,method):
    if frappe.db.exists("Investment Portfolio Segment" , {'jv_of_exit' : self.name}):
        ips, parent = frappe.db.get_value("Investment Portfolio Segment", {'jv_of_exit' : self.name}, ["name", 'parent'])
        if ips and parent:
            frappe.db.delete("Investment Portfolio Segment", {"name": ips})
        total = 0
        parent_doc =  frappe.get_doc("Investment Portfolio" , parent )
        for row in parent_doc.investment_portfolio_segment:
            total += row.get("exit_qty")

        parent_doc.db_set("pending_qty" , flt(parent_doc.qty - total, 9))
        parent_doc.set_status()
   
    if frappe.db.exists("Investment Portfolio",self.cheque_no):
        
        doc= frappe.get_doc("Investment Portfolio",self.cheque_no)
        if doc.jv_of_entry == self.name:
            doc.jv_of_entry = None
            if doc.docstatus == 1:
                doc.cancel()
    
            url = get_url_to_form("Investment Portfolio", doc.name)
            frappe.msgprint(_("Investment Portfolio <a href='{0}'>{1}</a> has been cancelled.").format(url, frappe.bold(doc.name)))

   
    

       
    







  