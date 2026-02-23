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
5. **Partial Encashment** - Allow encashing portion of entitled days
6. **Liability Tracking** - Track remaining vacation salary for finance accruals

---

## Implementation Status

### Completed Features

- [x] Vacation Salary Rule child doctype
- [x] HRMS Qatar Settings - vacation salary configuration
- [x] Vacation Salary doctype with all fields
- [x] Rule matching logic (by service years and department)
- [x] Entitlement calculation with pro-rating
- [x] Per-day rate calculation (formula-based and fixed)
- [x] Additional Salary creation on submit
- [x] GL Entry creation for Payment Entry mode
- [x] `set_total_advance_paid()` for Payment Entry integration
- [x] Status management (Draft/Unpaid/Paid/Cancelled)
- [x] Client script for form behavior
- [x] Vacation Request link
- [x] Duplicate/overlap validation with warnings
- [x] Currency precision handling
- [x] Total Service Years for rule matching (from DOJ)
- [x] Years of Service for pro-rating (from rejoining)
- [x] Salary Slip hook for status update
- [x] Partial encashment support
- [x] Employee Liability Report - As of Date filter
- [x] Utility functions module

---

## Key Concepts

### Service Period Calculation

| Concept | Description | Used For |
|---------|-------------|----------|
| **Calculation Start Date** | Last rejoining date OR date of joining | Pro-rating entitlement |
| **Calculation Date** | Date up to which entitlement is calculated | End of calculation period |
| **Days Worked** | `calculation_date - calculation_start_date` | Pro-rating |
| **Years of Service** | `days_worked / days_in_year` | Pro-rating entitlement |
| **Total Service Years** | `(calculation_date - date_of_joining) / days_in_year` | Rule matching |

### Days in Year Setting

Configurable in HRMS Qatar Settings:

| Value | Description | Use Case |
|-------|-------------|----------|
| 365 | Standard calendar year | Most common |
| 360 | 12 months x 30 days | Banking/Financial calculation |
| 335 | 11 months working year | Companies where 11 months = 1 year |

### Vacation Salary Rules

Rules determine annual vacation days entitlement based on:
- **Min/Max Service Years**: Years of service range for the rule
- **Department**: Optional - makes rule specific to a department
- **Priority**: Lower number = higher priority (within same specificity)
- **Annual Vacation Days**: Days entitled per year

**Rule Matching Priority:**
1. Rules with matching department (more specific, +1000 score)
2. Rules without department (generic)
3. Within same specificity, use priority field (lower = better)

**Example Rules:**

| Priority | Rule Name | Min Years | Max Years | Department | Days |
|----------|-----------|-----------|-----------|------------|------|
| 1 | Admin < 5 years | 0 | 5 | Administration | 30 |
| 2 | General < 5 years | 0 | 5 | | 21 |
| 3 | All 5+ years | 5 | 0 | | 30 |

### Calculation Formulas

**Pro-rated Entitlement:**
```
vacation_days_entitled = (days_worked / days_in_year) x annual_vacation_days
```

**Vacation Salary Amount:**
```
vacation_salary_amount = days_to_encash x per_day_rate
```

---

## Components

### 1. Vacation Salary Rule (Child Table)

**DocType Name:** Vacation Salary Rule
**Parent:** HRMS Qatar Settings
**Location:** `hrms_qatar/doctype/vacation_salary_rule/`

| Field | Type | Description |
|-------|------|-------------|
| rule_name | Data | Description (e.g., "Admin < 5 years") |
| min_service_years | Float | Minimum years (inclusive), default 0 |
| max_service_years | Float | Maximum years (0 = unlimited) |
| department | Link | Specific department (blank = all) |
| annual_vacation_days | Int | Days entitled per year |
| priority | Int | Rule matching priority (lower = higher) |

### 2. HRMS Qatar Settings

**Location:** `hrms_qatar/doctype/hrms_qatar_settings/`

**Vacation Salary Section:**

| Field | Type | Description |
|-------|------|-------------|
| vacation_salary_component | Link | Salary Component for Additional Salary |
| days_in_year | Select | 365, 360, or 335 |
| vacation_salary_rules | Table | Entitlement rules |

### 3. Vacation Salary (Main DocType)

**Location:** `hrms_qatar/doctype/vacation_salary/`

**DocType Properties:**
- **Is Submittable:** Yes
- **Track Changes:** Yes
- **Naming Rule:** By "Naming Series" (HR-VSAL-.YYYY.-)
- **Extends:** AccountsController (for GL entry support)

#### Fields:

**Section: Employee**

| Field | Type | Description |
|-------|------|-------------|
| naming_series | Select | HR-VSAL-.YYYY.- |
| employee | Link | Required |
| employee_name | Data | Auto-fetched, read-only |
| department | Link | Auto-fetched, read-only |
| company | Link | Required |
| vacation_request | Link | Optional link to Vacation Request |
| posting_date | Date | Default: Today |
| calculation_date | Date | Required - date for calculation |

**Section: Service Calculation** (collapsible)

| Field | Type | Description |
|-------|------|-------------|
| calculation_start_date | Date | Last rejoining or DOJ, read-only |
| days_worked | Int | Days from start to calculation_date |
| days_in_year_used | Int | Days in year from settings |
| years_of_service | Float | Current period (for pro-rating) |
| total_service_years | Float | From DOJ (for rule matching) |
| matched_rule | Data | Rule name that was matched |
| annual_entitlement | Int | Days per year from rule |
| vacation_days_entitled | Float | Pro-rated total entitlement |
| calculation_formula | Small Text | Shows formula used |

**Section: Encashment** (NEW)

| Field | Type | Description |
|-------|------|-------------|
| days_already_encashed | Float | Days from previous records |
| remaining_days | Float | Available for encashment |
| days_to_encash | Float | Days to encash (editable) |

**Section: Amount**

| Field | Type | Description |
|-------|------|-------------|
| per_day_rate | Currency | From Salary Structure (editable) |
| vacation_salary_amount | Currency | days_to_encash x rate |

**Section: Accounting**

| Field | Type | Description |
|-------|------|-------------|
| pay_via_payment_entry | Check | Toggle payment mode |
| expense_account | Link | For Payment Entry mode |
| payable_account | Link | For Payment Entry mode |
| currency | Link | From company default |
| paid_amount | Currency | Updated by Payment Entry |
| cost_center | Link | For Payment Entry mode |

**Section: Payroll**

| Field | Type | Description |
|-------|------|-------------|
| payroll_date | Date | For Additional Salary |
| additional_salary | Link | Created record, read-only |

**Section: More Info**

| Field | Type | Description |
|-------|------|-------------|
| amended_from | Link | Standard amended from field |
| status | Select | Draft/Unpaid/Paid/Cancelled |

**States:**

| Title | Color |
|-------|-------|
| Draft | Red |
| Unpaid | Orange |
| Paid | Green |
| Cancelled | Red |

---

## Partial Encashment Feature

Employees can take partial vacation salary:

1. System calculates total `vacation_days_entitled` based on rules
2. Checks for previously submitted Vacation Salary records with same `calculation_start_date`
3. Calculates: `remaining_days = vacation_days_entitled - days_already_encashed`
4. User can set `days_to_encash` to any value up to `remaining_days`
5. Amount is calculated based on `days_to_encash x per_day_rate`

**Example:**
```
Employee entitled to 30 days:
1. First encashment:  10 days -> remaining 20 days
2. Second encashment: 15 days -> remaining 5 days
3. Third encashment:   5 days -> remaining 0 days
```

**Validation:**
- `days_to_encash` cannot exceed `remaining_days`
- Multiple records with same `calculation_start_date` are allowed
- Overlapping periods with different start dates are blocked

---

## Payment Modes

### Mode 1: Additional Salary (Payroll)

Default mode (`pay_via_payment_entry = 0`)

**Flow:**
1. On submit, creates Additional Salary
2. Additional Salary picked up in Payroll Entry
3. Processed through Salary Slip
4. When Salary Slip submitted -> status = "Paid"

**Hook:** Salary Slip on_submit/on_cancel updates Vacation Salary status

### Mode 2: Payment Entry (Direct Payment)

Enabled via `pay_via_payment_entry = 1`

**Flow:**
1. On submit, creates GL entries:
   - Debit: Expense Account
   - Credit: Payable Account (party = Employee)
2. User creates Payment Entry against employee
3. Payment Entry reconciles with Vacation Salary
4. When fully paid -> status = "Paid"

**GL Entries:**
```
+------------------+--------+--------+
| Account          | Debit  | Credit |
+------------------+--------+--------+
| Expense Account  | Amount |        |
| Payable Account  |        | Amount |
+------------------+--------+--------+
Party: Employee (on Payable Account)
```

---

## Per Day Rate Calculation

Rate is determined in this priority:

1. **Formula-based:** If Salary Structure has `custom_leave_encashment_based_on_formula` enabled, evaluates `custom_leave_encashment_formula`
2. **Assignment Rate:** `leave_encashment_amount_per_day` from Salary Structure Assignment
3. **Structure Rate:** `leave_encashment_amount_per_day` from Salary Structure

---

## Utility Functions

**Location:** `hrms_qatar/utils/vacation_salary.py`

| Function | Description |
|----------|-------------|
| `get_vacation_salary_settings()` | Get HRMS Qatar Settings singleton |
| `get_days_in_year()` | Get days in year setting |
| `get_calculation_start_date(employee)` | Get start date (rejoining or DOJ) |
| `get_total_service_years(employee, date)` | Calculate years from DOJ |
| `get_service_period_details(employee, date)` | Get all service period info |
| `get_vacation_salary_rule(employee, years)` | Match rule by service years |
| `get_vacation_days_entitled(employee, date)` | Calculate pro-rated entitlement |
| `get_per_day_rate(employee, date)` | Get rate from salary structure |
| `get_days_already_encashed(employee, start_date)` | Get encashed days from records |
| `calculate_vacation_salary(employee, date)` | Full calculation with all details |

**Return values from `calculate_vacation_salary()`:**
- `vacation_days_entitled` - Total entitled days
- `days_already_encashed` - Days already claimed
- `remaining_days` - Days available for encashment
- `annual_entitlement` - Days per year from rule
- `matched_rule` - Rule name
- `per_day_rate` - Rate per day
- `vacation_salary_amount` - Full entitlement amount
- `remaining_vacation_salary` - Liability (remaining amount)
- `service_details` - Service period details

---

## Employee Liability Report

**Location:** `hrms_qatar/report/employee_liability/`

### Features

- Shows **remaining** vacation salary liability (not full entitlement)
- **As of Date** filter for accrual calculations
- Combines vacation salary, gratuity, and advances
- PDF/Print export for individual employees
- Summary cards with totals
- Chart visualization

### Filters

| Filter | Type | Description |
|--------|------|-------------|
| Company | Link | Required |
| As of Date | Date | Default: Today - for accrual calculations |
| Department | Link | Optional |
| Employee | Link | Optional |

### Columns

| Column | Description |
|--------|-------------|
| Employee ID | Employee ID |
| Employee Name | Employee name |
| Department | Employee department |
| Date of Joining | DOJ |
| Years of Service | Calculated as of the report date |
| Remaining Days | Vacation days not yet encashed |
| Vacation Salary Liability | Amount for remaining days |
| Gratuity Amount | Calculated gratuity |
| Advances Outstanding | Employee advances not returned |
| Total Liability | Vacation Salary + Gratuity |

---

## File Structure

```
hrms_qatar/
├── doctype/
│   ├── hrms_qatar_settings/
│   │   ├── hrms_qatar_settings.json
│   │   └── hrms_qatar_settings.py
│   ├── vacation_salary/
│   │   ├── vacation_salary.json
│   │   ├── vacation_salary.py
│   │   └── vacation_salary.js
│   └── vacation_salary_rule/
│       ├── vacation_salary_rule.json
│       └── vacation_salary_rule.py
├── overrides/
│   └── salary_slip.py          # Status update hook
├── report/
│   └── employee_liability/
│       ├── employee_liability.json
│       ├── employee_liability.py
│       └── employee_liability.js
├── utils/
│   └── vacation_salary.py      # Shared utility functions
└── hooks.py                    # Salary Slip doc_events
```

---

## Hooks Configuration

```python
# hooks.py
doc_events = {
    "Salary Slip": {
        "on_submit": "hrms_qatar.hrms_qatar.overrides.salary_slip.update_vacation_salary_status",
        "on_cancel": "hrms_qatar.hrms_qatar.overrides.salary_slip.update_vacation_salary_status",
    },
}
```

---

## Workflow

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
    │    3. Calculate total_service_years from DOJ              │
    │    4. Match vacation salary rule (by total years + dept)  │
    │    5. Calculate vacation_days_entitled (pro-rated)        │
    │    6. Get days_already_encashed from previous records     │
    │    7. Calculate remaining_days                            │
    │    8. Set days_to_encash (default to remaining)           │
    │    9. Get per_day_rate from Salary Structure              │
    │   10. Calculate vacation_salary_amount                    │
    └───────────────────────────────────────────────────────────┘
    │
    ├─── Before Submit ─────────────────────────────────────────┐
    │    1. Validate days_to_encash <= remaining_days           │
    │    2. Validate no overlapping periods (different starts)  │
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
(Previous period's remaining days are lost/reset)
```

---

## Validation Rules

### Warning (on validate)

- Shows info about existing encashments for same service period
- Warns about overlapping periods with different start dates

### Block (on submit)

- `days_to_encash` cannot exceed `remaining_days`
- Overlapping periods with different `calculation_start_date` are blocked
- Zero or negative amount is blocked

---

## Integration Points

### A. Vacation Request
- Optional link to track which vacation the salary is for
- Filter shows only approved requests for selected employee

### B. Employee Rejoining
- `get_last_rejoining_date()` returns latest rejoining date
- Automatically affects next Vacation Salary calculation
- Resets service period for pro-rating

### C. Salary Structure
- Uses `custom_leave_encashment_based_on_formula` and `custom_leave_encashment_formula`
- Falls back to `leave_encashment_amount_per_day`

### D. Payment Entry
- Vacation Salary appears in "Get Outstanding Invoices" (via party = Employee)
- `set_total_advance_paid()` called to update `paid_amount`
- Status updated automatically

### E. Payroll (Salary Slip)
- Additional Salary appears in earnings
- Hook updates Vacation Salary status on submit/cancel

### F. Employee Liability Report
- Uses shared utility functions
- Shows remaining liability (not full entitlement)
- As of Date filter for accrual calculations

---

## Answered Questions

1. **Partial payment** - Yes, partial encashment is supported. Employee can encash any portion of remaining days.

2. **Multiple Vacation Salaries** - Yes, multiple records allowed for same service period (partial encashment). System tracks cumulative days.

3. **Deductions** - No automatic deductions. Full amount is paid for days encashed.

4. **Previous vacation salary** - System tracks `days_already_encashed` and shows `remaining_days`. New encashment only for remaining.

---

## Future Enhancements

- [ ] Bulk vacation salary creation
- [ ] Integration with Leave Application for automatic vacation salary
- [ ] Email notifications on status changes
- [ ] Vacation salary report with period-wise breakdown
- [ ] Vacation Request "Create Vacation Salary" button

---

*Document Created: 2026-02-23*
*Last Updated: 2026-02-23*
