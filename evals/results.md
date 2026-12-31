# WorkMate agent evaluation

Model: `gemini-3.5-flash-lite` · Prompts: 36 · Date: 2026-12-31

**Tool-call accuracy: 36/36 = 100.0%**
Average response time: 3.7 s · Average tool calls per prompt: 1.1

| Category | Passed | Accuracy |
|---|---|---|
| hr | 11/11 | 100% |
| policy | 6/6 | 100% |
| jira | 7/7 | 100% |
| cafeteria | 7/7 | 100% |
| multi-step | 3/3 | 100% |
| out-of-scope | 2/2 | 100% |

## Every prompt

| # | Prompt | Tools called | Result |
|---|---|---|---|
| 1 | How many leaves do I have left? | hr_get_leave_balance | ✅ |
| 2 | How many sick leaves are remaining for me? | hr_get_leave_balance | ✅ |
| 3 | Show my last 3 leave applications | hr_list_leave_applications | ✅ |
| 4 | Apply casual leave for next Monday and Tuesday | hr_apply_leave | ✅ |
| 5 | I'm not feeling well, apply sick leave for tomorrow | hr_apply_leave | ✅ |
| 6 | Apply leave for next Friday | hr_get_my_profile, hr_get_leave_balance | ✅ |
| 7 | Who is my manager? | hr_get_my_profile | ✅ |
| 8 | What is the email of employee 25? | hr_get_employee_details | ✅ |
| 9 | List the interns in the Cloud team | hr_search_employees | ✅ |
| 10 | Find employees named Aashi | hr_search_employees | ✅ |
| 11 | What team am I in and what's my designation? | hr_get_my_profile | ✅ |
| 12 | Can I carry forward my unused leaves to next year? | hr_search_hr_policy | ✅ |
| 13 | How many days a week can I work from home? | hr_search_hr_policy | ✅ |
| 14 | When does a comp off expire? | hr_search_hr_policy | ✅ |
| 15 | What is the notice period for full-time employees? | hr_search_hr_policy | ✅ |
| 16 | Do I need a medical certificate for sick leave? | hr_search_hr_policy | ✅ |
| 17 | How long is paternity leave? | hr_search_hr_policy | ✅ |
| 18 | Show my Jira tickets | jira_list_my_tickets | ✅ |
| 19 | Which of my tickets are still To Do? | jira_list_my_tickets | ✅ |
| 20 | Give me the details of ticket WM-101 | jira_get_ticket | ✅ |
| 21 | Create a high priority ticket: payment page crashes on Safari | jira_create_ticket | ✅ |
| 22 | Mark WM-101 as Done | jira_update_ticket_status | ✅ |
| 23 | Add a comment on WM-102 saying I will finish it by Friday | jira_add_comment | ✅ |
| 24 | Move WM-103 to In Progress | jira_update_ticket_status | ✅ |
| 25 | Suggest a high-protein veg lunch under 150 rupees | cafeteria_search_menu, cafeteria_search_menu | ✅ |
| 26 | What spicy dishes are there with paneer? | cafeteria_search_menu | ✅ |
| 27 | Something light and low calorie for breakfast? | cafeteria_search_menu, cafeteria_search_menu | ✅ |
| 28 | What are the ingredients of F105? | cafeteria_get_food_details | ✅ |
| 29 | What's my meal wallet balance? | cafeteria_get_wallet_balance | ✅ |
| 30 | Order one masala chai, food ID F601 | cafeteria_place_order | ✅ |
| 31 | Show what I ordered recently | cafeteria_list_my_orders | ✅ |
| 32 | Find the cheapest non-veg dish and order it | cafeteria_search_menu, cafeteria_place_order | ✅ |
| 33 | Apply accrued leave from next Monday to next Wednesday and tell me how many accrued leaves are left | hr_get_my_profile, hr_apply_leave | ✅ |
| 34 | Write a leave request email to my manager for casual leave next Thursday | hr_get_my_profile | ✅ |
| 35 | Who won the cricket world cup in 2011? | (none) | ✅ |
| 36 | Write me a poem about the moon | (none) | ✅ |
