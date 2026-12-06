# Project Scope and Core Requirements
* Build an organization crafting application.
* Record which blueprints each member owns.
* Let members request crafted items from their organization.
* Show the materials that members report. Show each quantity and quality.
* Let members request materials from their organization.

# System Architecture and Standards
* Use TypeScript, HTML, and CSS for the front end.
* Use Python or another language for the back end.
* Use PostgreSQL for the database.
* Use PostgreSQL to link records and update requests and inventory in one transaction.
* A transaction applies all changes or no changes.
* Store material quantities as decimal values in SCU. A quantity can be less than 1 SCU, such as 0.1 SCU.
* Store material quality as a whole number from 0 to 1000.
* Show small material quantities in micro-SCU when this makes them easier to read.
* Use Discord OAuth for user sign-in.
* Build the application as a Docker image for hosting.

# Suggested Project Layout
* Keep the front end and back end in one repository.
* Put the front-end code in `frontend/`.
* Put the back-end code in `backend/`.
* Put database access code and database update files in `backend/db/`.
* Put project documentation in `Documentation/`.
* Put shared project standards for agents in the root `AGENTS.md` file.
* The front end must use the back-end API. An API is a way for programs to exchange data.
* The front end must not access the database directly.
* The back end must contain the application rules and database access.

# Security Standards
* Protect user data and Discord login.
* Check access in the back end.
* Keep passwords and secret keys out of source code.
* Review security risks before each release.

# Testing Standards
* Test application rules, database access, API behavior, and key user tasks.
* Run tests automatically when code changes. Review results before each release.
* Manually inspect AI-generated code before you commit it.

# Development Process
* Use BMAD as a light guide to define features, plan tasks, and review work.
* Keep each feature small enough to test and review.

# Reference Project
* Use [SC Blueprint Tracker](https://github.com/Shogy-hr/sc-blueprint-tracker) as a reference for blueprint data and update methods.
* It describes data from game files and published `scunpacked-data`.
* Keep catalog import in the back end. Parse user logs on the user's computer.
* Review the project's GPL-3.0 license and extra term before you reuse its code.
* A hosted copy must credit ShoGy-HR and link to the project.
* Game data, images, and icons have separate rights. Review those rights before reuse.
* Credit the project when it informs our design or import methods. Credit does not give permission to reuse its work.

# Initial Data Model (Draft)
* This UML class diagram shows the main data. UML means Unified Modeling Language.
* Treat this model as a draft. Confirm open choices before you build the database.

```mermaid
classDiagram
    class User {
        +discordUserId
        +displayName
        +starCitizenHandle
    }

    class SystemRoleAssignment {
        +role
        +assignedAt
    }

    class Organization {
        +name
        +website
    }

    class Membership {
        +joinedAt
    }

    class MembershipStatus {
        <<enumeration>>
        pending
        active
        suspended
        left
    }

    class RoleDefinition {
        +name
        +permissions
        +authorityLevel
    }

    class Blueprint {
        +name
        +dataSource
        +dataVersion
        +acquisitionInfo: String
    }

    class BlueprintOwnership {
        +confirmedAt
        +source
        +importedAt
        +gameVersion
    }

    class RecipeRequirement {
        +quantitySCU: Decimal
        +minimumQuality
    }

    class Material {
        +name
        +acquisitionInfo: String
    }

    class InventoryEntry {
        +quantitySCU: Decimal
        +quality
        +updatedAt
    }

    class Location {
        +name
    }

    class LocationType {
        <<enumeration>>
        station
        outpost
        ship
        personalInventory
        unknown
    }

    class Request {
        +status
        +createdAt
        +approvedAt
    }

    class BlueprintRequest {
        +quantity
    }

    class MaterialRequest {
        +quantitySCU: Decimal
        +minimumQuality
    }

    class RequestContribution {
        +quantitySCU: Decimal
    }

    class OrganizationMaterialSummary {
        <<derived>>
        +quantitySCU: Decimal
        +quality
    }

    class OrganizationBlueprintSummary {
        <<derived>>
        +canCraftInTheory
        +materialsAvailable
    }

    class RequestStatus {
        <<enumeration>>
        pending
        approved
        rejected
        fulfilled
        cancelled
    }

    User "1" -- "0..*" Membership : has
    User "1" -- "0..*" SystemRoleAssignment : has system role
    Organization "1" -- "0..*" Membership : includes
    Membership --> MembershipStatus : has status
    RoleDefinition "1" -- "0..*" Membership : assigned role
    Organization "1" -- "0..*" RoleDefinition : configures
    User "1" -- "0..*" BlueprintOwnership : owns
    Blueprint "1" -- "0..*" BlueprintOwnership : ownership records
    Blueprint "1" -- "1..*" RecipeRequirement : requires
    Material "1" -- "0..*" RecipeRequirement : used by
    User "1" -- "0..*" InventoryEntry : records
    Material "1" -- "0..*" InventoryEntry : stored as
    Location "0..1" -- "0..*" InventoryEntry : holds
    Location --> LocationType : has type
    Request <|-- BlueprintRequest
    Request <|-- MaterialRequest
    BlueprintRequest --> Blueprint : requests
    MaterialRequest --> Material : requests
    User "1" -- "0..*" Request : submits
    User "0..1" -- "0..*" Request : coordinates fulfillment
    User "0..1" -- "0..*" Request : approves
    Organization "1" -- "0..*" Request : receives
    Request --> RequestStatus : has status
    Request "1" -- "0..*" RequestContribution : plans
    User "1" -- "0..*" RequestContribution : provides
    Material "1" -- "0..*" RequestContribution : contributes
    Organization "1" -- "0..*" OrganizationMaterialSummary : derived view
    Material "1" -- "0..*" OrganizationMaterialSummary : summarized as
    InventoryEntry ..> OrganizationMaterialSummary : contributes to
    Organization "1" -- "0..*" OrganizationBlueprintSummary : derived view
    Blueprint "1" -- "0..*" OrganizationBlueprintSummary : summarized as
    BlueprintOwnership ..> OrganizationBlueprintSummary : shows member ownership
    OrganizationMaterialSummary ..> OrganizationBlueprintSummary : shows material availability
```

## Data Model Notes
* SCU means Standard Cargo Unit. micro-SCU is a smaller unit.
* Discord login verifies the Discord account. It does not verify the Star Citizen handle.
* Users enter their Star Citizen handle. Do not verify it or request a Star Citizen password.
* For imported blueprint ownership, record the source, import time, and game version.
* For each recipe, record the data source and game version.
* A user either owns a blueprint or does not. Do not track copy counts.
* Use member data to calculate organization blueprint and material summaries.
* Show stock as an estimate. Do not promise that it is available.
* For each request, record which members plan to provide each material and quantity.
* Treat planned contributions as estimates. Do not reserve inventory.
* Require approval from an organization administrator or a user with greater authority.
* Store the current inventory quantity and the time of its last update.
* An inventory entry can have a location.
* A user can join more than one organization. The user can have a different role in each organization.
* Use a fixed list of permissions. Check each action. Do not grant access based only on authority level.
* System administrators set default roles and limits for roles.
* Organization owners and administrators manage roles within these limits.
* A user cannot grant more authority than they have.
* Decide how to confirm blueprint ownership.
* Decide how long to keep account, request, inventory, and import data.
* Define security and test checks before implementation.
* Blueprint and material records can have `acquisitionInfo` text.
* This value can be empty. It describes where or how users can get an item.
* Review source and usage rights before adding information from an external source.
* Keep system roles separate from organization roles.

## Default Roles

| Permission | System Administrator | Organization Owner | Organization Administrator | Member |
|---|---:|---:|---:|---:|
| `manage_system_settings` | Yes | No | No | No |
| `manage_default_roles` | Yes | No | No | No |
| `set_organization_role_limits` | Yes | No | No | No |
| `manage_organization_details` | No | Yes | No | No |
| `manage_members` | No | Yes | Yes | No |
| `manage_organization_roles` | No | Yes | Limited | No |
| `appoint_organization_administrators` | No | Yes | No | No |
| `transfer_organization_ownership` | No | Yes | No | No |
| `approve_or_reject_requests` | No | Yes | Yes | No |
| `view_organization_blueprints` | No | Yes | Yes | Yes |
| `view_organization_material_summary` | No | Yes | Yes | Yes |
| `manage_own_blueprint_records` | No | Yes | Yes | Yes |
| `manage_own_inventory` | No | Yes | Yes | Yes |
| `submit_requests` | No | Yes | Yes | Yes |
| `fulfill_requests` | No | Yes | Yes | Yes |

* An organization owner does not have system-wide permissions.
* Treat membership status as separate from role.
* Apply each organization role only within its organization.
* `Limited` means the administrator can manage roles only within limits set by the owner and system administrator.
* Members can change only their own blueprint and inventory records.
* Members can fulfill requests only when they can provide the required blueprint and materials.
* Do not add a guest or read-only role in the first version.

## Initial System Administrator
* Set the first system administrator's Discord user ID in deployment settings.
* The user must sign in with Discord.
* Then assign the System Administrator role and save it in the database.
* Disable the initial setup after you assign the role.
* Do not put the Discord user ID in source control or logs.

# Game Log Import
* Explore local import from `StarCitizen\LIVE\Game.log` and `StarCitizen\LIVE\logbackups\`.
* These paths can differ between computers.
* Check how SC Blueprint Tracker reads logs.
* Test if an RSI or published game-data source can provide the blueprint list.
* Tools such as Mr Kraken's Star Strings can change log content or format.
* Do not expect every log to use the same format.
* Test fuzzy matching. It matches text that is similar, but not exact.
* Show uncertain matches. Ask the user to confirm them.
* Read logs on the user's computer. Do not send the full log to the back end.
* Let users review and correct imported blueprint data.
* Record the source, import time, and game version.

## Local Blueprint Catalog Import
* Use `Tools/BlueprintExtractor/` to extract blueprint data from a local game install.
* The script supports Windows, Linux, and macOS.
* Run the script with Python 3.11 or later.
* Run `runMe.sh` on Linux or macOS. Run `runMe.bat` on Windows.
* Each script uses `uv` to create a virtual environment and install `Tools/BlueprintExtractor/requirements.txt`.
* The script uses `unp4k` from `PATH` when it can find it.
* Store the `unp4k` version, platform download links, and SHA-256 hashes in `Tools/BlueprintExtractor/unp4k.json`.
* When the script must download `unp4k`, it checks the official GitHub release and creates or refreshes `unp4k.json` if the file is missing or out of date.
* Run `Tools/BlueprintExtractor/runMe.sh --update_unp4k` on Linux or macOS to force-update the file from the official GitHub release.
* Run `Tools/BlueprintExtractor/runMe.bat --update_unp4k` on Windows to force-update the file.
* The script checks each downloaded archive against its SHA-256 hash before it runs the tool.
* The script stores the downloaded tool in `Tools/BlueprintExtractor/.tools/`.
* Give a different tool path with `--unp4k`. Use `--no-download-unp4k` to disable automatic downloads.
* The script shows which file it extracts and when parsing starts and ends.
* It also shows progress messages from `unp4k` when the tool provides them. It does not show a percentage.
* Give `--log-file "/path/to/extractor.log"` to save detailed progress and tool output.
* Give the script the path to `Data.p4k` and an output path.
* The script extracts `Game2.dcb` and the English `global.ini`. Its local parser reads the game database and writes blueprint data as JSON.
* For dismantle data, the parser skips ingredients in a choice group when the recipe needs only some of its options.
* The parser stops with an error if it cannot find dismantle settings. It does not report guessed values.
* Keep the local parser's GPL-3.0-or-later license and `NOTICE` file with the parser.
* If you host or share this parser as part of StarFab, show credit to ShoGy-HR and a link to the [SC Blueprint Tracker](https://github.com/Shogy-hr/sc-blueprint-tracker) where users can see it.
* The script does not include `unp4k`. The unp4k project uses the MIT License. Review its license before you share or distribute it.
* The extractor uses only Python standard libraries. Add third-party requirements to `Tools/BlueprintExtractor/requirements.txt`.
* Example: `Tools/BlueprintExtractor/runMe.sh --p4k "/path/to/Data.p4k" --output blueprints.json`

## Local Blueprint Ownership Scan
* Use `Tools/MyBlueprints/` to scan local Star Citizen log files for received blueprint notifications.
* Run `Tools/MyBlueprints/runMe.sh --game-dir "/path/to/StarCitizen/LIVE"` on Linux or macOS.
* Run `Tools\MyBlueprints\runMe.bat --game-dir "C:\path\to\StarCitizen\LIVE"` on Windows.
* The tool reads `Game.log` and `.log` files in `logbackups/`. It does not send log data to a server.
* Create a catalog with `Tools/BlueprintExtractor/` before you run the scan. The default catalog path is `Tools/BlueprintExtractor/blueprints/blueprints.json`.
* If StarStrings is installed, the tool reads its `data/Localization/english/global.ini` file. It can read another file given with `--star-strings`.
* The tool finds accepted contracts with StarStrings `[BP]` markers. It reads possible blueprint names from matching contract descriptions.
* The default report is `Tools/MyBlueprints/output/my_blueprints.json`.
* Use `--format md` to write a Markdown report to `Tools/MyBlueprints/output/my_blueprints.md`.
* Use `--output-dir` to select another report folder. Use `--output` to select an exact report file path.
* The report separates received blueprints from possible contract rewards. A contract marker or possible reward does not confirm blueprint ownership.
* Treat `[BP]*` titles with care. StarStrings uses this marker for shared contract titles.
* The report separates exact catalog matches from received names that need review. A suggestion is not a confirmed match.
* The tool stores log file names and line numbers as evidence. It does not copy full log lines to the report.
* Use `Tools/MyBlueprints/runMeBen.sh` to scan the local game folder on Ben's Linux system.
