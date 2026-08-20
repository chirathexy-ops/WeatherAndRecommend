## Weather API System & Weather-Driven Product Recommender

This project is a **weather data API system and weather-driven product recommender** built with **Python and FastAPI**.

It retrieves weather forecasts, weather warnings, and earthquake data from the **Central Weather Administration (CWA) Open Data API**, processes the data, and stores it in a SQLite database.

The system also integrates product data and recommends products based on weather conditions for a specified county and area, such as low temperature, rain, strong wind, and UV index.

### Key Features

- **Weather API**: Query weather forecast data by county or county and area.
- **Weather Warnings API**: Retrieve weather warnings issued by the Central Weather Administration.
- **Earthquake API**: Retrieve earthquake time, magnitude, affected area, intensity, and intensity color.
- **Weather-Driven Product Recommender**: Analyze weather conditions, county-level warnings, and earthquake records from the past two weeks to recommend relevant products.
- **SQLite Integration**: Process and store weather-related data using Pandas and NumPy with SQLite.
- **Interactive API Documentation**: Built-in Swagger UI provided by FastAPI for API testing and documentation.

### Tech Stack

| Category | Technology / Package |
| :--- | :--- |
| **Programming Language** | Python |
| **Web Framework** | FastAPI |
| **API Server** | Uvicorn |
| **Data Processing** | Pandas, NumPy |
| **Database** | SQLite |
| **Database Toolkit** | SQLAlchemy |
| **HTTP Requests** | Requests |
| **Environment Variables** | python-dotenv |

---

### System Architecture

```text
       ┌────────────────────────────────────────┐
       │     CWA Open Data API                  │
       └───────────────────┬────────────────────┘
                           │
                 Weather / Warnings / Earthquakes
                           │
                           ▼
                  Python / Requests
                           │
                           ▼
               Data Processing
                (Pandas / NumPy)
                           │
                           ▼
                     SQLite
                           ▲
                           │
              df_weather_product_test.csv
                           │
                           ▼
                        FastAPI
                           │
       ┌──────────────┬────┴───────┬────────────────┐
       ▼              ▼             ▼                ▼
 Weather API    Warning API    Earthquake API   Product API
```

### Data Processing Flow

1. Retrieve weather, warning, and earthquake data from the CWA Open Data API.
2. Send HTTP requests using Requests and parse the returned JSON data.
3. Process and clean the data using Pandas and NumPy.
4. Store the processed data in SQLite.
5. Expose the data through FastAPI endpoints.
6. Analyze weather conditions, warnings, and earthquake records in the product recommendation API.
7. Return matching weather conditions and recommended products.

---

### Product Recommendation Logic

The system analyzes weather data for the specified county and area. When a condition is met, the system searches the product dataset for matching `Weather_Type` values.

| Condition | Threshold |
| :--- | :--- |
| **Low Temperature** | `MinT ≤ 15°C` |
| **High Temperature** | `MaxT ≥ 28°C` |
| **Rain** | Weather description `Wx` contains "雨" |
| **Strong Wind** | `Beaufort scale ≥ 6` |
| **High UV** | `UVI_value ≥ 6` |
| **Weather Warnings** | Analyze active warnings for the specified county |
| **Earthquakes** | Analyze earthquake records from the past two weeks |

When multiple conditions are met, the system combines products from different matching categories and removes duplicate products before returning the results.

---

### API Endpoints

After starting the application, the following endpoints are available.

Swagger UI:

`http://127.0.0.1:8000/docs`

| Method | Endpoint | Description | Example |
| :--- | :--- | :--- | :--- |
| `GET` | `/` | API navigation page | `/` |
| `GET` | `/get_weather_data/{county}` | Query weather by county | `/get_weather_data/臺北市` |
| `GET` | `/get_weather_data/{county}/{area}` | Query weather by county and area | `/get_weather_data/臺北市/信義區` |
| `GET` | `/get_warning_data` | Retrieve weather warnings | `/get_warning_data` |
| `GET` | `/get_earthquake_data` | Retrieve earthquake information | `/get_earthquake_data` |
| `GET` | `/recommend_product/{county}/{area}` | Get weather-based product recommendations | `/recommend_product/臺北市/信義區` |

### API Navigation

Open:

`http://127.0.0.1:8000/`

to view the available API endpoints and example links.

Swagger UI:

`http://127.0.0.1:8000/docs`

provides interactive API documentation, parameter information, response formats, and API testing.

---

### Database Structure

The system uses `weather_data.db` to store processed data.

| Table | Description |
| :--- | :--- |
| `all_weather_data` | Weather data for counties and areas, including temperature, humidity, wind speed, Beaufort scale, and UV index |
| `warning_data` | Weather warning data |
| `earthquake_data` | Earthquake time, magnitude, area, intensity, and intensity color |
| `df_weather_product` | Product data imported from `df_weather_product_test.csv` |

---

### API Key Configuration

Create a `.env` file:

```env
CWA_API_KEY=YOUR_CWA_API_KEY
```

The application reads the CWA API key from the environment variable.

---

### Quick Start

#### 1. Install Dependencies

```bash
pip install fastapi uvicorn requests pandas numpy sqlalchemy python-dotenv
```

#### 2. Configure the API Key

Create a `.env` file in the same directory as `weather_recommend.py`:

```env
CWA_API_KEY=YOUR_CWA_API_KEY
```

#### 3. Run the Application

```bash
python weather_recommend.py
```

After starting the application:

- **API Navigation**: `http://127.0.0.1:8000/`
- **Swagger UI**: `http://127.0.0.1:8000/docs`

---

## 📌 Project Highlights

- Integrated multiple CWA Open Data APIs into a single FastAPI service.
- Processed structured JSON weather data using Pandas and NumPy.
- Designed SQLite data storage for weather, warning, earthquake, and product data.
- Implemented county and area-based weather queries.
- Developed rule-based product recommendation logic based on multiple weather conditions.
- Provided interactive API documentation and testing through FastAPI Swagger UI.