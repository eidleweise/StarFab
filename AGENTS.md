# Agent instructions

## Language

Write all project documentation and all responses from agents in ASD-STE100 Simplified Technical English.

Use short sentences and active voice. Use one instruction per sentence. Use approved words from ASD-STE100. Define technical terms when needed.

## Project standards

Read `Documentation/InitialScopeAndRequirements.md` before you change the design or code.
Follow the confirmed decisions in that document.
Update the project documents when the user confirms a new decision.

## Checks

### Security

Validate all data that enters the back end.
Use parameterized database queries. Keep user text separate from query commands.
Use trusted libraries for Discord login and other security functions.
Protect secret keys. Do not put secret keys in source files or logs.
Collect only the user data that the application needs.
Treat imported files as untrusted input.
Check organization access for every read and change.
Review security risks when you change login, permissions, data import, or personal data.
Fix critical and high-risk security issues before release.

### Testing

Add or update tests for each code change.
Test rules, invalid input, database and API behavior, and key user tasks.
Test permission limits and access between organizations.
Test imports with valid, changed, and invalid files.
Run the relevant tests before you report a change as complete.
Inspect AI-generated code before you commit it.
Report any test or security check that you cannot complete.
Do not claim that a check passed unless you ran it and saw a successful result.
