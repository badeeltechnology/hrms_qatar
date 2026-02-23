# Vacation Salary Implementation Plan

## Overview

Vacation Salary (Leave Salary) is a Middle East HR requirement where employees receive salary payment when going on annual vacation. The entitlement is calculated based on:
- Years of service
- Department (some departments have different entitlements)
- Pro-rated calculation from last rejoining date or date of joining

## Key Requirements

1. **Rule-based entitlement** - Different days based on service years and department
2. **Separate from Vacation Request** - Issued closer to travel date
3. **Flexible payment options** (similar to Leave Encashment):
   - Via Additional Salary (processed in Payroll)
   - Via Payment Entry (direct payment with GL entries)
4. **Integration with existing system**:
   - Links to Vacation Request (optional)
   - Uses Salary Structure for per-day rate calculation
   - Resets calculation on Employee Rejoining

---

## Components to Implement

### 1. Vacation Salary Rule (Child Table)

**DocType Name:** Vacation Salary Rule
**Parent:** HRMS Qatar Settings

| Field | Type | Options | Description |
|-------|------|---------|-------------|
| rule_name | Data | | Description (e.g., "Admin < 5 years") |
| min_service_years | Float | | Minimum years (inclusive), default 0 |
| max_service_years | Float | | Maximum years (0 = unlimited) |
| department | Link | Department | Specific department (blank = all) |
| annual_vacation_days | Int | | Days entitled per year |
| priority | Int | | Rule matching priority (lower = higher priority) |

**Example Rules:**

| Priority | Rule Name | Min Years | Max Years | Department | Days |
|----------|-----------|-----------|-----------|------------|------|
| 1 | Admin < 5 years | 0 | 5 | Administration | 30 |
| 2 | General < 5 years | 0 | 5 | | 21 |
| 3 | All 5+ years | 5 | 0 | | 30 |

**Rule Matching Logic:**
1. Filter rules where `min_service_years <= employee_years`
2. If `max_service_years > 0`, also check `employee_years < max_service_years`
3. If department specified, match employee's department
4. Rules with specific department have higher priority than generic rules
5. Sort by priority field (ascending)
6. Return first matching rule

---

### 2. HRMS Qatar Settings Updates

Add new section for Vacation Salary configuration:

| Field | Type | Options | Description |
|-------|------|---------|-------------|
| **Section: Vacation Salary** | | | |
| vacation_salary_rules | Table | Vacation Salary Rule | Entitlement rules |
| vacation_salary_component | Link | Salary Component | Component for Additional Salary |
| days_in_year | Select | 365\n360\n335 | Days used for year calculation (default: 365) |
| days_in_year_description | HTML | | Shows explanation of selected option |

**Days in Year Options:**
| Value | Description | Use Case |
|-------|-------------|----------|
| 365 | Standard calendar year | Most common |
| 360 | 12 months × 30 days | Banking/Financial calculation |
| 335 | 11 months working year | Companies where 11 months work = 1 year entitlement |

**Calculation Formula:**
```
years_of_service = days_worked / days_in_year
vacation_days_entitled = (days_worked / days_in_year) × annual_entitlement
```

---

### 3. Vacation Salary (New DocType)

**DocType Properties:**
- **Name:** Vacation Salary
- **Module:** Hrms Qatar
- **Is Submittable:** Yes
- **Track Changes:** Yes
- **Naming Rule:** By "Naming Series" field
- **Extends:** AccountsController (for GL entry support)

#### Fields:

**Section: Employee**
| Field | Type | Options | Description |
|-------|------|---------|-------------|
| naming_series | Select | HR-VSAL-.YYYY.- | Configurable via Naming Series |
| employee | Link | Employee | Required |
| employee_name | Data | fetch_from: employee.employee_name | Read-only |
| department | Link | Department, fetch_from: employee.department | Read-only |
| company | Link | Company, fetch_from: employee.company | Required |

**Column Break**
| Field | Type | Options | Description |
|-------|------|---------|-------------|
| vacation_request | Link | Vacation Request | Optional link |
| posting_date | Date | default: Today | Posting date |
| calculation_date | Date | | Date for entitlement calculation (travel date), Required |

**Section: Service Calculation** (collapsible)
| Field | Type | Options | Description |
|-------|------|---------|-------------|
| calculation_start_date | Date | | Last rejoining or DOJ, Read-only |
| days_worked | Int | | Days from start to calculation_date, Read-only |
| days_in_year_used | Int | | Days in year used for calculation (from settings), Read-only |
| years_of_service | Float | precision: 2 | days_worked / days_in_year, Read-only |

**Column Break**
| Field | Type | Options | Description |
|-------|------|---------|-------------|
| matched_rule | Data | | Rule name that was matched, Read-only |
| annual_entitlement | Int | | Days per year from rule, Read-only |
| vacation_days_entitled | Float | precision: 1 | Pro-rated days, Read-only |
| calculation_formula | Small Text | | Shows formula used (e.g., "1000 / 365 × 30 = 82.2"), Read-only |

**Section: Amount**
| Field | Type | Options | Description |
|-------|------|---------|-------------|
| per_day_rate | Currency | options: currency | From Salary Structure (editable for override) |
| vacation_salary_amount | Currency | options: currency | days × rate, Read-only |

**Section: Accounting**
| Field | Type | Options | Description |
|-------|------|---------|-------------|
| pay_via_payment_entry | Check | default: 0 | Process via Payment Entry instead of Payroll |
| expense_account | Link | Account | depends_on: pay_via_payment_entry, mandatory_depends_on |
| payable_account | Link | Account | depends_on: pay_via_payment_entry, mandatory_depends_on |

**Column Break**
| Field | Type | Options | Description |
|-------|------|---------|-------------|
| currency | Link | Currency | fetch_from: company default, Read-only |
| paid_amount | Currency | options: currency | depends_on: pay_via_payment_entry, Read-only |

**Section: Accounting Dimensions** (depends_on: pay_via_payment_entry)
| Field | Type | Options | Description |
|-------|------|---------|-------------|
| cost_center | Link | Cost Center | mandatory_depends_on: pay_via_payment_entry |

**Section: Payroll** (depends_on: eval:doc.pay_via_payment_entry==0)
| Field | Type | Options | Description |
|-------|------|---------|-------------|
| payroll_date | Date | | For Additional Salary |
| additional_salary | Link | Additional Salary | Created record, Read-only |

**Section: More Info**
| Field | Type | Options | Description |
|-------|------|---------|-------------|
| amended_from | Link | Vacation Salary | Standard amended from field |
| status | Select | Draft\nUnpaid\nPaid\nCancelled | Read-only |

**States (for status indicator):**
| Title | Color |
|-------|-------|
| Draft | Red |
| Unpaid | Orange |
| Paid | Green |
| Cancelled | Red |

---

### 4. Python Implementation

**File:** `vacation_salary.py`

```python
# Copyright (c) 2026, Badeel Technology and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, date_diff

from erpnext.accounts.general_ledger import make_gl_entries
from erpnext.controllers.accounts_controller import AccountsController

from hrms.hr.utils import set_employee_name, validate_active_employee


class VacationSalary(AccountsController):
    def validate(self):
        set_employee_name(self)
        validate_active_employee(self.employee)
        self.calculation_date = self.calculation_date or getdate()
        self.calculate_vacation_salary()
        self.set_status()

    def before_submit(self):
        if not self.vacation_salary_amount or self.vacation_salary_amount <= 0:
            frappe.throw(_("Cannot submit with zero or negative vacation salary amount"))

    def on_submit(self):
        if self.pay_via_payment_entry:
            self.create_gl_entries()
        else:
            self.create_additional_salary()

    def on_cancel(self):
        if self.additional_salary:
            frappe.get_doc("Additional Salary", self.additional_salary).cancel()
            self.db_set("additional_salary", "")

        if self.pay_via_payment_entry:
            self.create_gl_entries(cancel=True)
            self.ignore_linked_doctypes = ["GL Entry", "Payment Ledger Entry"]

        self.set_status(update=True)

    @frappe.whitelist()
    def calculate_vacation_salary(self):
        """Calculate vacation salary based on service period and rules."""
        self.set_calculation_start_date()
        self.set_service_details()
        self.set_entitlement_from_rules()
        self.set_per_day_rate()
        self.set_vacation_salary_amount()

    def set_calculation_start_date(self):
        """Get start date: last rejoining > opening_last_rejoining_date > DOJ"""
        from hrms_qatar.hrms_qatar.doctype.employee_rejoining.employee_rejoining import (
            get_last_rejoining_date,
        )

        start_date = get_last_rejoining_date(self.employee)
        if not start_date:
            start_date = frappe.db.get_value("Employee", self.employee, "date_of_joining")

        self.calculation_start_date = start_date

    def set_service_details(self):
        """Calculate days worked and years of service."""
        if not self.calculation_start_date or not self.calculation_date:
            return

        start = getdate(self.calculation_start_date)
        end = getdate(self.calculation_date)

        if start >= end:
            frappe.throw(_("Calculation start date must be before calculation date"))

        self.days_worked = date_diff(end, start)

        # Get days_in_year from settings (default 365)
        settings = frappe.get_single("HRMS Qatar Settings")
        days_in_year = cint(settings.days_in_year) or 365

        self.days_in_year_used = days_in_year
        self.years_of_service = flt(self.days_worked / days_in_year, 2)

    def set_entitlement_from_rules(self):
        """Match vacation salary rule and set entitlement."""
        rule = get_vacation_salary_rule(self.employee, self.years_of_service)

        if rule:
            self.matched_rule = rule.rule_name
            self.annual_entitlement = rule.annual_vacation_days

            # Get days_in_year from settings (default 365)
            settings = frappe.get_single("HRMS Qatar Settings")
            days_in_year = cint(settings.days_in_year) or 365

            self.vacation_days_entitled = flt(
                (self.days_worked / days_in_year) * rule.annual_vacation_days, 1
            )

            # Store calculation formula for display
            self.calculation_formula = (
                f"({self.days_worked} / {days_in_year}) × {rule.annual_vacation_days} = {self.vacation_days_entitled}"
            )
        else:
            frappe.msgprint(
                _("No matching Vacation Salary Rule found. Please configure rules in HRMS Qatar Settings."),
                alert=True,
                indicator="orange"
            )
            self.matched_rule = None
            self.annual_entitlement = 0
            self.vacation_days_entitled = 0

    def set_per_day_rate(self):
        """Get per-day rate from Salary Structure."""
        if self.per_day_rate:  # Allow manual override
            return

        from hrms.payroll.doctype.salary_structure_assignment.salary_structure_assignment import (
            get_assigned_salary_structure,
        )

        salary_structure = get_assigned_salary_structure(self.employee, self.calculation_date)
        if not salary_structure:
            frappe.msgprint(_("No Salary Structure assigned"), alert=True)
            self.per_day_rate = 0
            return

        structure_doc = frappe.get_cached_doc("Salary Structure", salary_structure)

        # Check if formula-based calculation is enabled
        if (
            structure_doc.get("custom_leave_encashment_based_on_formula")
            and structure_doc.get("custom_leave_encashment_formula")
        ):
            from hrms_qatar.hrms_qatar.overrides.leave_encashment import evaluate_encashment_formula
            self.per_day_rate = evaluate_encashment_formula(
                self.employee,
                salary_structure,
                self.calculation_date,
                structure_doc.custom_leave_encashment_formula
            )
            return

        # Fallback to fixed rate
        rate = frappe.db.get_value(
            "Salary Structure Assignment",
            filters={
                "employee": self.employee,
                "salary_structure": salary_structure,
                "docstatus": 1,
                "from_date": ["<=", self.calculation_date],
            },
            fieldname="leave_encashment_amount_per_day",
            order_by="from_date desc",
        )

        if not rate:
            rate = frappe.db.get_value(
                "Salary Structure", salary_structure, "leave_encashment_amount_per_day"
            )

        self.per_day_rate = flt(rate)

    def set_vacation_salary_amount(self):
        """Calculate total vacation salary amount."""
        self.vacation_salary_amount = flt(self.vacation_days_entitled) * flt(self.per_day_rate)

    def set_status(self, update=False):
        """Set document status based on payment state."""
        precision = self.precision("paid_amount")
        status = None

        if self.docstatus == 0:
            status = "Draft"
        elif self.docstatus == 2:
            status = "Cancelled"
        elif self.docstatus == 1:
            if self.pay_via_payment_entry:
                if flt(self.paid_amount, precision) >= flt(self.vacation_salary_amount, precision):
                    status = "Paid"
                else:
                    status = "Unpaid"
            else:
                # For Additional Salary mode, check if salary slip is submitted
                if self.is_additional_salary_processed():
                    status = "Paid"
                else:
                    status = "Unpaid"

        if update:
            self.db_set("status", status)
            self.notify_update()
        else:
            self.status = status

    def is_additional_salary_processed(self):
        """Check if Additional Salary has been processed in a Salary Slip."""
        if not self.additional_salary:
            return False

        # Check if any submitted salary slip contains this additional salary
        return frappe.db.exists(
            "Salary Detail",
            {
                "parenttype": "Salary Slip",
                "docstatus": 1,
                "additional_salary": self.additional_salary
            }
        )

    def create_additional_salary(self):
        """Create Additional Salary for payroll processing."""
        settings = frappe.get_single("HRMS Qatar Settings")
        if not settings.vacation_salary_component:
            frappe.throw(_("Please set Vacation Salary Component in HRMS Qatar Settings"))

        additional_salary = frappe.new_doc("Additional Salary")
        additional_salary.company = self.company
        additional_salary.employee = self.employee
        additional_salary.currency = self.currency
        additional_salary.salary_component = settings.vacation_salary_component
        additional_salary.payroll_date = self.payroll_date or self.calculation_date
        additional_salary.amount = self.vacation_salary_amount
        additional_salary.overwrite_salary_structure_amount = 0
        additional_salary.ref_doctype = self.doctype
        additional_salary.ref_docname = self.name
        additional_salary.submit()

        self.db_set("additional_salary", additional_salary.name)

    def set_total_advance_paid(self):
        """Update paid amount from Payment Ledger (called by Payment Entry)."""
        from frappe.query_builder.functions import Abs, Sum

        aple = frappe.qb.DocType("Advance Payment Ledger Entry")
        paid_amount = (
            frappe.qb.from_(aple)
            .select(Abs(Sum(aple.amount)).as_("paid_amount"))
            .where(
                (aple.company == self.company)
                & (aple.against_voucher_type == self.doctype)
                & (aple.against_voucher_no == self.name)
                & (aple.delinked == 0)
            )
        ).run(as_dict=True)[0].paid_amount or 0

        if flt(paid_amount) > self.vacation_salary_amount:
            frappe.throw(_("Paid Amount cannot be greater than Vacation Salary Amount"))

        self.db_set("paid_amount", paid_amount)
        self.set_status(update=True)

    def create_gl_entries(self, cancel=False):
        """Create GL entries for Payment Entry mode."""
        gl_entries = self.get_gl_entries()
        make_gl_entries(gl_entries, cancel)

    def get_gl_entries(self):
        """Get GL entry list for vacation salary."""
        gl_entry = []

        # Payable entry (Credit)
        gl_entry.append(
            self.get_gl_dict(
                {
                    "account": self.payable_account,
                    "credit": self.vacation_salary_amount,
                    "credit_in_account_currency": self.vacation_salary_amount,
                    "against": self.expense_account,
                    "party_type": "Employee",
                    "party": self.employee,
                    "against_voucher_type": self.doctype,
                    "against_voucher": self.name,
                    "cost_center": self.cost_center,
                },
                item=self,
            )
        )

        # Expense entry (Debit)
        gl_entry.append(
            self.get_gl_dict(
                {
                    "account": self.expense_account,
                    "debit": self.vacation_salary_amount,
                    "debit_in_account_currency": self.vacation_salary_amount,
                    "against": self.payable_account,
                    "cost_center": self.cost_center,
                },
                item=self,
            )
        )

        return gl_entry


def get_vacation_salary_rule(employee, years_of_service):
    """
    Get matching vacation salary rule based on service years and department.

    Priority:
    1. Rules with matching department (more specific)
    2. Rules without department (generic)
    3. Within same specificity, use priority field
    """
    department = frappe.db.get_value("Employee", employee, "department")
    settings = frappe.get_single("HRMS Qatar Settings")

    if not settings.vacation_salary_rules:
        return None

    matching_rules = []
    for rule in settings.vacation_salary_rules:
        # Check minimum service years
        if years_of_service < flt(rule.min_service_years):
            continue

        # Check maximum service years (0 means no limit)
        if rule.max_service_years and years_of_service >= flt(rule.max_service_years):
            continue

        # Check department match
        if rule.department and rule.department != department:
            continue

        # Calculate specificity score
        # Department match gets higher priority (1000 bonus)
        # Lower priority number = higher priority
        specificity = (1000 if rule.department else 0) - (rule.priority or 0)
        matching_rules.append((specificity, rule))

    if matching_rules:
        # Sort by specificity (descending) to get most specific rule first
        matching_rules.sort(key=lambda x: x[0], reverse=True)
        return matching_rules[0][1]

    return None
```

---

### 5. Workflow

```
┌─────────────────────────────────────────────────────────────────┐
│                      VACATION SALARY FLOW                        │
└─────────────────────────────────────────────────────────────────┘

Vacation Request (Approved, vacation_salary = Allowed)
    │
    │ [Create Vacation Salary] button
    ▼
Vacation Salary (Draft)
    │
    ├─── On Validate ───────────────────────────────────────────┐
    │    1. Get calculation_start_date (last rejoining or DOJ)  │
    │    2. Calculate days_worked and years_of_service          │
    │    3. Match vacation salary rule (by years + department)  │
    │    4. Calculate vacation_days_entitled (pro-rated)        │
    │    5. Get per_day_rate from Salary Structure              │
    │    6. Calculate vacation_salary_amount                    │
    └───────────────────────────────────────────────────────────┘
    │
    ▼
Vacation Salary (Submit)
    │
    ├─── If pay_via_payment_entry = 0 (Additional Salary) ──────┐
    │    1. Create Additional Salary                            │
    │       - salary_component from Settings                    │
    │       - ref_doctype = "Vacation Salary"                   │
    │       - ref_docname = vacation_salary.name                │
    │    2. Set status = "Unpaid"                               │
    │    3. Additional Salary picked up in Payroll              │
    │    4. When Salary Slip submitted → status = "Paid"        │
    └───────────────────────────────────────────────────────────┘
    │
    ├─── If pay_via_payment_entry = 1 (Payment Entry) ──────────┐
    │    1. Create GL Entries:                                  │
    │       - Expense Account (Dr)                              │
    │       - Payable Account (Cr) with party = Employee        │
    │    2. Set status = "Unpaid"                               │
    │    3. User creates Payment Entry:                         │
    │       - Party Type: Employee                              │
    │       - Gets outstanding from Vacation Salary             │
    │    4. Payment Entry updates paid_amount via hook          │
    │    5. When fully paid → status = "Paid"                   │
    └───────────────────────────────────────────────────────────┘

Employee Rejoining (Submit)
    │
    ▼
Resets calculation_start_date for next Vacation Salary
```

---

### 6. Integration Points

#### A. Vacation Request
- Add button "Create Vacation Salary" when `vacation_salary = Allowed` and submitted
- Show linked Vacation Salary in dashboard/links

#### B. Employee Rejoining
- `get_last_rejoining_date()` function returns latest rejoining date
- Automatically affects next Vacation Salary calculation

#### C. Salary Structure
- Uses existing `custom_leave_encashment_based_on_formula` and `custom_leave_encashment_formula`
- Falls back to `leave_encashment_amount_per_day`

#### D. Payment Entry
- Vacation Salary appears in "Get Outstanding Invoices" (via party = Employee)
- `set_total_advance_paid()` called to update `paid_amount`
- Status updated automatically

#### E. Payroll (Salary Slip)
- Additional Salary appears in earnings
- When Salary Slip submitted, Vacation Salary status → "Paid"

---

### 7. Files to Create

| File | Type | Description |
|------|------|-------------|
| `vacation_salary_rule/vacation_salary_rule.json` | DocType | Child table for rules |
| `vacation_salary/vacation_salary.json` | DocType | Main doctype |
| `vacation_salary/vacation_salary.py` | Controller | Python logic |
| `vacation_salary/vacation_salary.js` | Client Script | Form behavior |

### 8. Files to Modify

| File | Changes |
|------|---------|
| `hrms_qatar_settings.json` | Add vacation_salary_rules table, vacation_salary_component field |
| `vacation_request.js` | Add "Create Vacation Salary" button |
| `hooks.py` | Add Payment Entry hook if needed |

---

### 9. Implementation Steps

#### Phase 1: Core Setup
- [ ] Create Vacation Salary Rule child doctype
- [ ] Update HRMS Qatar Settings with vacation salary fields
- [ ] Create Vacation Salary doctype (JSON)

#### Phase 2: Python Logic
- [ ] Implement VacationSalary controller (extends AccountsController)
- [ ] Implement rule matching logic
- [ ] Implement entitlement calculation
- [ ] Implement per-day rate calculation

#### Phase 3: Payment Integration
- [ ] Additional Salary creation on submit
- [ ] GL Entry creation for Payment Entry mode
- [ ] `set_total_advance_paid()` for Payment Entry integration
- [ ] Status management

#### Phase 4: UI & Integration
- [ ] Client script for form behavior
- [ ] Add "Create Vacation Salary" button to Vacation Request
- [ ] Dashboard links

#### Phase 5: Testing
- [ ] Test rule matching with various scenarios
- [ ] Test Additional Salary flow
- [ ] Test Payment Entry flow
- [ ] Test cancellation

---

## Questions to Clarify

1. **Partial payment** - Should we allow partial payment via Payment Entry? (Leave Encashment does not)
2. **Multiple Vacation Salaries** - Can employee have multiple unpaid vacation salaries?
3. **Deductions** - Should any deductions be applied to vacation salary?
4. **Previous vacation salary** - Should we deduct previously paid vacation salary for same period?

---

*Document Created: 2026-02-23*
*Last Updated: 2026-02-23*
