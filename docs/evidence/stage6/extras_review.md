# Stage 6: review of the tool's extra tests (run1)

This is the student's own review of the 14 tests that the tool listed in run1 but the answer key does not ("Listed, not in key" in `results.md`). It is done after scoring against the frozen answer key, so the headline results in `results.md` and `results.json` do not change, whatever the answers below. The reviewer saw the tool's reasons and quotes, shown with each test, while judging.

Sources: ticket text from `data/tickets/`; titles and steps from `data/test_library.csv`; the tool's action, reason, ticket quote and step quotes from run1's export (`run1/Txx.csv`); the tool's group from run1's run log (`run1/Txx.log.jsonl`, `candidate` events), because the export has no group column.

## Rules (copied word for word from `src/impact_check/prompts/impact_prompt_v1.md`)

Groups:

- likely: a step performs or checks the changed behavior.
- possibly: a step depends on the changed behavior without performing it.

Rules:

- Login rule: a generic "Log in as..." setup step does not count for login or password changes. Only a step that works the login page itself (enters credentials, clicks Log in, checks a login message or page) counts.
- Visual-only changes: a change to spacing, fonts or CSS that changes no text or behavior affects a test only if a step checks the page's general appearance.

## T01 (6 extra tests)

Ticket (`data/tickets/T01.txt`):

```text
T01: Require two-factor authentication at login

All users must now use two-factor authentication (2FA) to log in. Users choose one of two methods: a code sent by SMS, or a code from an authenticator app.

- After entering their password, users enter a 2FA code. Once the code is accepted, they stay logged in for the rest of their session as before. The code is not asked for again until the session ends.
- Existing users who have not set up 2FA are prompted to set it up when they log in. They have 14 days to do so. After 14 days, they cannot use TaskTrail until 2FA is set up.
- New accounts set up 2FA while the account is being created. A setup window walks the user through choosing SMS or an authenticator app. This applies to people creating a new team on the sign-up page and to people joining a team from an email invite.
- The "Remember me" checkbox on the login page has been removed.
```

### T01 · TC-03 · Account locks after five failed login attempts

Steps (`data/test_library.csv`):

```text
1. Open the TaskTrail login page.
2. Enter a valid email and an incorrect password five times in a row.
3. Verify the message "Your account is locked for 15 minutes" is displayed.
4. Enter the correct password.
5. Verify the user still cannot log in until 15 minutes have passed.
```

Tool, run1: group possibly, action update.

- Reason: Entering the correct password after lockout now leads to a 2FA prompt; the still-cannot-log-in check depends on login flow.
- Ticket quote: After entering their password, users enter a 2FA code.
- Step quote: Enter the correct password.

Affected? (yes/no): no

Why (one line): irrelevant, it wouldnt check 2fa if your account is locked out even if the password is correct. im fairly certain login processes check the password, account status, then 2fa in that order

### T01 · TC-08 · Session times out after 30 minutes of inactivity

Steps (`data/test_library.csv`):

```text
1. Log in as a member user.
2. Leave the browser idle for 30 minutes.
3. Click any link in TaskTrail.
4. Verify the user is sent to the login page with the message "Your session has expired".
```

Tool, run1: group possibly, action update.

- Reason: After session timeout the user logs in again, which now involves 2FA; the code is only asked once per session.
- Ticket quote: The code is not asked for again until the session ends.
- Step quote: Verify the user is sent to the login page with the message "Your session has expired".

Affected? (yes/no): no

Why (one line): this wouldnt break the test and said test doesnt mention logging in again after the session expiring

### T01 · TC-11 · Change password from Account settings

Steps (`data/test_library.csv`):

```text
1. Log in as a member user.
2. Open Account settings and select the Security tab.
3. Enter the current password and a new password of at least 8 characters.
4. Click "Update password".
5. Log out and log in with the new password.
6. Verify the login succeeds.
```

Tool, run1: group likely, action update.

- Reason: Logging in with the new password now requires a 2FA code, so the login step and expected result must change.
- Ticket quote: After entering their password, users enter a 2FA code.
- Step quote: Log out and log in with the new password.

Affected? (yes/no): yes

Why (one line): after changing your password and relogging in youd be prompted with 2fa, but the test isnt specifically about logging in moreso the password, so im not sure if this counts as "likely"

### T01 · TC-15 · Delete account

Steps (`data/test_library.csv`):

```text
1. Log in as a member user who owns no projects.
2. Open Account settings and click "Delete account".
3. Type "DELETE" in the confirmation box and click "Confirm".
4. Verify the user is logged out and sees the message "Your account has been deleted".
5. Try to log in with the same credentials and verify the login fails.
```

Tool, run1: group possibly, action update.

- Reason: Login attempt with deleted credentials happens at the login page, where the 2FA step now applies; failure point may change.
- Ticket quote: After entering their password, users enter a 2FA code.
- Step quote: Try to log in with the same credentials and verify the login fails.

Affected? (yes/no): no

Why (one line): 2fa would never even trigger in the first place, the credentials wouldnt be recognized anymore

### T01 · TC-41 · Invite a new user to the team

Steps (`data/test_library.csv`):

```text
1. Log in as an admin user.
2. Open Team settings and click "Invite".
3. Enter the email "newuser@example.com" and select the role "Member".
4. Open the invitation email, click "Join team", and set a password.
5. Verify the new user lands on the Projects dashboard.
```

Tool, run1: group likely, action update.

- Reason: Joining from an email invite now includes a 2FA setup window during account creation.
- Ticket quote: This applies to people creating a new team on the sign-up page and to people joining a team from an email invite.
- Step quote: Open the invitation email, click "Join team", and set a password.

Affected? (yes/no): yes

Why (one line): this was missed by me on the answer key, when the user is signing up to join the team theyd have to set up 2fa

### T01 · TC-43 · Remove a user from the team

Steps (`data/test_library.csv`):

```text
1. Log in as an admin user and open Team settings.
2. Click "Remove" next to a member and confirm.
3. Verify the member is no longer in the team list.
4. Try to log in as the removed member and verify the message "You no longer have access to this team" is displayed.
```

Tool, run1: group possibly, action update.

- Reason: Removed member's login attempt now passes through 2FA flow; where the access message appears may change.
- Ticket quote: After entering their password, users enter a 2FA code.
- Step quote: Try to log in as the removed member and verify the message "You no longer have access to this team" is displayed.

Affected? (yes/no): yes

Why (one line): user still has an account, just removed access to the team, so the 2fa would kick in

## T04 (2 extra tests)

Ticket (`data/tickets/T04.txt`):

```text
T04: Stronger password requirements

Passwords must now meet a stricter standard. A password is accepted only if it has:
- at least 12 characters
- at least 1 number
- at least 1 special character
- at least 2 capital letters

The password is checked against these rules before it is accepted, and a password that does not meet them is rejected. The rules apply everywhere a password is set: creating a new account (new team sign-up or joining from an invite), changing a password, and resetting a password.

Users whose current password does not meet the new standard must reset it the next time they log in.
```

### T04 · TC-01 · Log in with valid credentials

Steps (`data/test_library.csv`):

```text
1. Open the TaskTrail login page.
2. Enter the email "member@example.com" and the password "Passw0rd!".
3. Click "Log in".
4. Verify the Projects dashboard is displayed.
```

Tool, run1: group likely, action update.

- Reason: The test logs in with a password that fails the new standard, so the user would be forced to reset it at login.
- Ticket quote: Users whose current password does not meet the new standard must reset it the next time they log in.
- Step quote: Enter the email "member@example.com" and the password "Passw0rd!".

Affected? (yes/no): yes

Why (one line): that password wouldnt work anymore under the stricter standards, so this test would break

### T04 · TC-04 · Remember me keeps the user logged in

Steps (`data/test_library.csv`):

```text
1. Open the TaskTrail login page.
2. Enter valid credentials and check the "Remember me" checkbox.
3. Click "Log in".
4. Close the browser and open TaskTrail again.
5. Verify the user is still logged in.
```

Tool, run1: group possibly, action update.

- Reason: The login uses existing valid credentials that may fail the new standard and trigger a forced reset.
- Ticket quote: Users whose current password does not meet the new standard must reset it the next time they log in.
- Step quote: Enter valid credentials and check the "Remember me" checkbox.

Affected? (yes/no): no

Why (one line): no details on the password they used to login with, this is irrelevant, we'd assume the password meets the standard

## T05 (2 extra tests)

Ticket (`data/tickets/T05.txt`):

```text
T05: Required due dates and Overdue label

Tasks can no longer be created without a due date. The due date field is now required when creating a task, and the Create task button stays disabled until a date is entered.

Tasks that pass their due date without being completed now show an "Overdue" label on the task card. "Overdue" is also a new option in the search filters, so users can list only overdue tasks.

Existing tasks with no due date are left as they are. They do not need a date and are never marked overdue. No new board column is added.
```

### T05 · TC-23 · Create a task

Steps (`data/test_library.csv`):

```text
1. Log in as a member user and open a project.
2. Click "Add task".
3. Enter the title "Draft homepage copy" and click "Save".
4. Verify the task appears in the To Do column.
```

Tool, run1: group likely, action update.

- Reason: Task creation without a due date is no longer allowed; the test must enter a due date before saving.
- Ticket quote: The due date field is now required when creating a task, and the Create task button stays disabled until a date is entered.
- Step quote: Enter the title "Draft homepage copy" and click "Save".

Affected? (yes/no): yes

Why (one line): no mention of putting a due date before saving the task, so this wouldnt work

### T05 · TC-33 · Filter tasks by status

Steps (`data/test_library.csv`):

```text
1. Log in as a member user and open a project.
2. Open the filter menu and select "Done".
3. Verify only completed tasks are shown.
```

Tool, run1: group possibly, action update.

- Reason: Overdue is a new search filter option; the filter menu test may need to cover or be checked against it.
- Ticket quote: "Overdue" is also a new option in the search filters, so users can list only overdue tasks.
- Step quote: Open the filter menu and select "Done".

Affected? (yes/no): no

Why (one line): this test has nothing to do with the other filters, its specifically for "done" projects

## T06 (1 extra test)

Ticket (`data/tickets/T06.txt`):

```text
T06: Remove project deletion

Projects can no longer be deleted by anyone, including admins. The Delete button has been removed from Project settings. Archiving is now the only way to take a project off the active list.
```

### T06 · TC-18 · Archive a project

Steps (`data/test_library.csv`):

```text
1. Log in as the owner of a project.
2. Open the project settings and click "Archive project".
3. Confirm the dialog.
4. Verify the project no longer appears in the active project list.
5. Verify the project appears under the "Archived" filter.
```

Tool, run1: group possibly, action update.

- Reason: Archiving is now the only way to remove a project from the active list; the test could also verify no Delete option is present.
- Ticket quote: Archiving is now the only way to take a project off the active list.
- Step quote: Open the project settings and click "Archive project".

Affected? (yes/no): no

Why (one line): an extension of this test has nothing to do with it, this test is specifically testing the "archive" functionality which hasnt been changed

## T07 (1 extra test)

Ticket (`data/tickets/T07.txt`):

```text
T07: Daily digest becomes a weekly digest

The daily digest email is replaced by a weekly digest, sent every Monday at 9:00 AM. The notification settings now describe it as a weekly digest, so users know what they are signing up for.
```

### T07 · TC-13 · Notification preferences save correctly

Steps (`data/test_library.csv`):

```text
1. Log in as a member user.
2. Open Account settings and select the Notifications tab.
3. Turn off "Email me when I am assigned a task".
4. Turn on "Send me a daily digest".
5. Click "Save" and reload the page.
6. Verify both choices are kept.
```

Tool, run1: group likely, action update.

- Reason: Step turns on the daily digest option, whose label now describes a weekly digest.
- Ticket quote: The notification settings now describe it as a weekly digest
- Step quote: Turn on "Send me a daily digest".

Affected? (yes/no): yes

Why (one line): daily digest has been replaced by a weekly digest, so this test doesnt reflect that accurately

## T08 (2 extra tests)

Ticket (`data/tickets/T08.txt`):

```text
T08: New Viewer role

Admins can now give people a new Viewer role, a team role alongside Admin and Member. Viewers can open projects and tasks but cannot edit them or post comments.

Admins choose the role when inviting someone to the team or when changing a person's role in Team settings. The role can be changed at any time, for example upgrading a Viewer to a Member. This is meant for people who only need to follow along, such as someone being shown a project.
```

### T08 · TC-41 · Invite a new user to the team

Steps (`data/test_library.csv`):

```text
1. Log in as an admin user.
2. Open Team settings and click "Invite".
3. Enter the email "newuser@example.com" and select the role "Member".
4. Open the invitation email, click "Join team", and set a password.
5. Verify the new user lands on the Projects dashboard.
```

Tool, run1: group likely, action update.

- Reason: Invite flow's role selection now includes Viewer; the test only selects Member and should cover the new option.
- Ticket quote: Admins choose the role when inviting someone to the team
- Step quote: Enter the email "newuser@example.com" and select the role "Member".

Affected? (yes/no): no

Why (one line): this suggestion is a test extension, which could be a separate test and this test alone's functionality and what it depends on hasnt been changed

### T08 · TC-42 · Change a user's role

Steps (`data/test_library.csv`):

```text
1. Log in as an admin user and open Team settings.
2. Change a member's role from "Member" to "Admin".
3. Log in as that user and verify the Team settings page is now available.
```

Tool, run1: group likely, action update.

- Reason: Role change in Team settings now offers Viewer, including upgrading a Viewer to a Member; the test covers only Member to Admin.
- Ticket quote: or when changing a person's role in Team settings
- Step quote: Change a member's role from "Member" to "Admin".

Affected? (yes/no): no

Why (one line): this is an extension of a test, the viewer role can be tested through other tests, this test that specifically tests switching the role from "Member" to "Admin" is unaffected and still works
