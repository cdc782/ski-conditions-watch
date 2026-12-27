Ski Conditions Watch

Ski Conditions Watch is a data collection and reporting system designed to provide reliable, structured ski-resort conditions and weather information for an AI-powered ski conditions agent.

The project combines resort-reported mountain operations with weather intelligence to help evaluate where conditions are improving, deteriorating, or likely to be best for skiing.

The system is designed to preserve historical data, identify meaningful changes, and provide a consistent data feed that an AI agent can interpret.

Project Goals

The primary goals are to:

* Collect current ski resort operating reports directly from resort data sources.
* Track individual lift and trail status, not just resort-wide summary counts.
* Capture resort-authored daily commentary and operational alerts.
* Incorporate weather forecasts and observed conditions.
* Preserve historical snapshots to identify changes over time.
* Provide a structured JSON feed for an AI ski conditions agent.
* Maintain a simple dashboard for human inspection.

Resorts

Current resort integrations:

* Loon Mountain
* Sugarbush

Additional resorts may be added as the collection system expands.

System Architecture

The project has three primary data components.

1. Resort Operations

Resort data is collected directly from available resort reporting APIs.

The collector currently retrieves:

* Daily resort reports and commentary
* Lift operating status
* Individual trail status
* Lift and trail counts
* Grooming information
* Terrain availability and acreage, where provided
* Operational alerts and lift notifications
* Source update timestamps

The system compares successive reports to identify lift and trail status changes.

Examples include:

* A lift changing from closed to open
* A lift going on mechanical hold
* A trail changing from closed to open
* Changes in the number of available trails or lifts

The original resort commentary is retained because it often provides important context that summary statistics cannot capture.

2. Weather Intelligence

Weather is a separate, core component of Ski Conditions Watch.

The goal is to combine resort-specific weather forecasts and observed conditions with the operational information collected from each mountain.

Snowology is the preferred primary weather guidance source for this project.

The weather component is intended to capture relevant information such as:

* Current and forecast temperatures
* Snowfall observations and forecasts
* Wind speed and direction
* Precipitation type, including rain, snow, and mixed precipitation
* Storm timing and expected duration
* Freezing levels and temperature changes
* Visibility and other conditions that affect skiing
* Forecast confidence and changes between forecast updates

Weather data should be retained historically where possible. This will allow the system to compare what was forecast with what actually occurred and identify meaningful forecast changes.

Weather and resort operations should remain separate data sources, but the AI agent should be able to evaluate them together.

For example, the agent should be able to consider whether:

* A forecasted storm is likely to improve conditions at a particular mountain.
* Strong winds may affect exposed lifts or summit operations.
* Warming temperatures may lead to rain, deteriorating snow, or changing surfaces.
* Recent snowfall has been followed by grooming or expanded terrain openings.
* A mountain’s current terrain availability makes an otherwise favorable forecast less attractive.

Implementation status: The current collector does not yet retrieve weather data. This is a planned component of the system, with Snowology as the preferred primary source.

3. Historical Data and Change Tracking

Historical data is important because a single report does not tell the whole story.

The collector archives a new resort snapshot when the normalized source data changes.

Historical snapshots are stored by resort under:

data/history/

This allows the system to retain a record of changing mountain conditions without creating unnecessary duplicate snapshots when the source data has not changed.

The same historical approach is intended for weather data.

Collection Schedule

GitHub Actions currently runs the resort collection workflow five times daily:

* 6:00 AM Eastern
* 9:00 AM Eastern
* 12:00 PM Eastern
* 3:00 PM Eastern
* 6:00 PM Eastern

The workflow can also be triggered manually.

All timestamps are stored with timezone information.

Data Storage

The primary current data feed is:

docs/latest.json

It contains:

* Collection timestamps
* Resort reports
* Lift and trail information
* Status changes
* Collection errors
* Stale-data indicators

The JSON feed is intended to be the primary interface for the AI agent.

Historical resort snapshots are stored under data/history/. Weather history will follow a similar structure when implemented.

Dashboard

The GitHub Pages dashboard provides a human-readable view of the collected information.

Dashboard:

https://cdc782.github.io/ski-conditions-watch/

Current JSON feed:

https://cdc782.github.io/ski-conditions-watch/latest.json

The dashboard is intended for quick inspection. The structured JSON data is the more important interface for automated analysis.

AI Ski Conditions Agent

The long-term objective is to use the collected information as the foundation for an AI ski conditions agent.

The agent should evaluate multiple factors rather than simply report which resort has the most open trails.

Potential evaluation factors include:

* Current and projected weather
* Recent and forecast snowfall
* Wind and temperature
* Open lifts and trails
* Terrain variety and availability
* Grooming and snow surface descriptions
* Tree and glade availability, where reported
* Operational disruptions
* Changes since the previous report
* Historical weather and operating trends

The agent should distinguish between current observed conditions, resort-provided commentary, and forecast information.

It should also identify when information is stale or unavailable rather than treating missing data as a normal operating condition.

Reliability and Data Quality

The collection system is designed to preserve the last successful report when a source temporarily fails.

When a collection fails:

* The previous successful report is retained.
* The report is marked as stale.
* A collection error is recorded.
* The workflow reports the failure.

Source timestamps and collection timestamps are retained separately so the age of the underlying information can be evaluated.

The system should avoid silently substituting one data source for another when a preferred source becomes unavailable.

Technology

Current implementation:

* Python
* Requests
* GitHub Actions
* GitHub repository storage
* GitHub Pages
* JSON

Development Roadmap

1. Complete and validate resort operations collection.
2. Expand historical tracking and operational change detection.
3. Integrate the weather data component, using Snowology as the preferred primary source.
4. Archive weather observations and forecast updates.
5. Combine weather and resort operations into a consistent data model.
6. Improve the dashboard to display weather alongside mountain conditions.
7. Develop the AI agent’s resort comparison and ski-condition evaluation capabilities.

⸻

Project principle: Collect the underlying information reliably, preserve its history, and let the AI agent evaluate the combined evidence rather than relying on a single summary or forecast.
