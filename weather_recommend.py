import os
import logging
from pathlib import Path
from contextlib import asynccontextmanager

import requests
import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text
from fastapi import FastAPI, HTTPException
import uvicorn
from dotenv import load_dotenv


# ============================================================
# 基本設定
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

# 讀取 .env
load_dotenv(BASE_DIR / ".env")

CWA_API_KEY = os.getenv("CWA_API_KEY")

if not CWA_API_KEY:
    raise RuntimeError(
        "找不到 CWA_API_KEY，請確認 crawler_weather 資料夾內有 .env"
    )


# ============================================================
# SQLite
# ============================================================

DATABASE_PATH = BASE_DIR / "weather_data.db"
DATABASE_URL = f"sqlite:///{DATABASE_PATH}"


# ============================================================
# 商品 CSV
# ============================================================

# 使用測試商品資料，不使用公司的正式商品資料
PRODUCT_CSV_PATH = BASE_DIR / "df_weather_product_test.csv"

PRODUCT_COLUMNS = [
    "L",
    "Category1",
    "M",
    "Category2",
    "B",
    "Category3",
    "B2",
    "Category4",
    "Check",
    "Weather_Type"
]


# ============================================================
# Logging
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s]: %(message)s"
)

logger = logging.getLogger(__name__)


# ============================================================
# 縣市代碼
# ============================================================

COUNTY_CODES = {
    "宜蘭縣": "003",
    "桃園市": "007",
    "新竹縣": "011",
    "苗栗縣": "015",
    "彰化縣": "019",
    "南投縣": "023",
    "雲林縣": "027",
    "嘉義縣": "031",
    "屏東縣": "035",
    "臺東縣": "039",
    "花蓮縣": "043",
    "澎湖縣": "047",
    "基隆市": "051",
    "新竹市": "055",
    "嘉義市": "059",
    "臺北市": "063",
    "高雄市": "067",
    "新北市": "071",
    "臺中市": "075",
    "臺南市": "079",
    "連江縣": "083",
    "金門縣": "087"
}


# ============================================================
# 建立資料庫連線
# ============================================================

def create_db_engine():
    return create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False}
    )


# ============================================================
# CWA API KEY
# ============================================================

def get_cwa_api_key():
    if not CWA_API_KEY:
        raise HTTPException(
            status_code=500,
            detail="CWA_API_KEY 沒有設定，請確認 .env"
        )

    return CWA_API_KEY


# ============================================================
# 縣市驗證
# ============================================================

def validate_county(county: str):

    if "台" in county:
        raise HTTPException(
            status_code=400,
            detail="只能打「臺」，請更正縣市名稱。"
        )

    if county not in COUNTY_CODES:
        raise HTTPException(
            status_code=400,
            detail="不存在的縣市資料，請檢查輸入。"
        )


# ============================================================
# 安全轉 float
# ============================================================

def safe_float(value):

    if value is None:
        return None

    if isinstance(value, str):
        value = value.strip()

        if value in ["", "-", "--", "X", "x"]:
            return None

    try:
        result = float(value)

        if np.isnan(result) or np.isinf(result):
            return None

        return result

    except (ValueError, TypeError):
        return None


# ============================================================
# JSON 安全處理
# ============================================================

def sanitize_for_json(obj):

    if obj is None:
        return None

    if isinstance(obj, dict):
        return {
            str(key): sanitize_for_json(value)
            for key, value in obj.items()
        }

    if isinstance(obj, (list, tuple)):
        return [
            sanitize_for_json(item)
            for item in obj
        ]

    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()

    if isinstance(obj, np.integer):
        return int(obj)

    if isinstance(obj, np.floating):

        value = float(obj)

        if np.isnan(value) or np.isinf(value):
            return None

        return value

    if isinstance(obj, float):

        if np.isnan(obj) or np.isinf(obj):
            return None

        return obj

    try:

        if pd.isna(obj):
            return None

    except (TypeError, ValueError):
        pass

    return obj


# ============================================================
# DataFrame -> JSON records
# ============================================================

def dataframe_to_records(df):

    if df is None or df.empty:
        return []

    records = df.to_dict(orient="records")

    return sanitize_for_json(records)


# ============================================================
# 取得 WeatherElement
# ============================================================

def get_weather_element(weather_elements, element_name):

    for element in weather_elements:

        if element.get("ElementName") == element_name:
            return element

    return None


# ============================================================
# 取得 Time
# ============================================================

def get_time_data(element, index):

    if element is None:
        return None

    times = element.get("Time", [])

    if index >= len(times):
        return None

    return times[index]


# ============================================================
# 取得 ElementValue
# ============================================================

def get_element_value(element, index, value_key):

    time_data = get_time_data(element, index)

    if time_data is None:
        return None

    element_values = time_data.get("ElementValue", [])

    if not element_values:
        return None

    return element_values[0].get(value_key)


# ============================================================
# 天氣資料 API
# ============================================================

def get_weather_data(county):

    validate_county(county)

    county_code = COUNTY_CODES[county]

    api_url = (
        "https://opendata.cwa.gov.tw/api/v1/rest/datastore/"
        f"F-D0047-{county_code}"
    )

    params = {
        "Authorization": get_cwa_api_key()
    }

    try:

        logger.info(f"========== {county} ==========")
        logger.info(f"開始取得 {county} 天氣資料")

        response = requests.get(
            api_url,
            params=params,
            timeout=30
        )

        logger.info(
            f"{county} API Status Code: "
            f"{response.status_code}"
        )

        if response.status_code != 200:

            logger.error(
                f"{county} API 請求失敗："
                f"{response.status_code}"
            )

            return None

        # --------------------------------------------------------
        # JSON
        # --------------------------------------------------------

        try:
            data = response.json()

        except ValueError:

            logger.error(
                f"{county} API 回傳不是合法 JSON"
            )

            return None

        # --------------------------------------------------------
        # records
        # --------------------------------------------------------

        records = data.get("records")

        if not records:

            logger.error(
                f"{county} 沒有 records"
            )

            return None

        # --------------------------------------------------------
        # Locations
        # --------------------------------------------------------

        locations_data = records.get("Locations")

        if locations_data is None:

            logger.error(
                f"{county} 找不到 Locations"
            )

            logger.error(
                f"records keys: {list(records.keys())}"
            )

            return None

        if not isinstance(locations_data, list):

            logger.error(
                f"{county} Locations 格式錯誤"
            )

            return None

        if len(locations_data) == 0:

            logger.error(
                f"{county} Locations 是空的"
            )

            return None

        # --------------------------------------------------------
        # Location
        # --------------------------------------------------------

        locations = locations_data[0].get(
            "Location",
            []
        )

        if not locations:

            logger.error(
                f"{county} 找不到 Location"
            )

            return None

        logger.info(
            f"{county} 共找到 {len(locations)} 個地點"
        )

        weather_rows = []

        # ========================================================
        # 每個地點
        # ========================================================

        for location_info in locations:

            location_name = location_info.get(
                "LocationName"
            )

            if not location_name:
                continue

            weather_elements = location_info.get(
                "WeatherElement",
                []
            )

            if not weather_elements:
                continue

            # ----------------------------------------------------
            # 找天氣元素
            # ----------------------------------------------------

            pop_element = get_weather_element(
                weather_elements,
                "12小時降雨機率"
            )

            min_t_element = get_weather_element(
                weather_elements,
                "最低溫度"
            )

            max_t_element = get_weather_element(
                weather_elements,
                "最高溫度"
            )

            rh_element = get_weather_element(
                weather_elements,
                "平均相對濕度"
            )

            ws_element = get_weather_element(
                weather_elements,
                "風速"
            )

            beaufort_element = get_weather_element(
                weather_elements,
                "蒲福風級"
            )

            min_at_element = get_weather_element(
                weather_elements,
                "最低體感溫度"
            )

            max_at_element = get_weather_element(
                weather_elements,
                "最高體感溫度"
            )

            wx_element = get_weather_element(
                weather_elements,
                "天氣現象"
            )

            uvi_element = get_weather_element(
                weather_elements,
                "紫外線指數"
            )

            # ----------------------------------------------------
            # 找主要時間軸
            # ----------------------------------------------------

            main_element = (
                pop_element
                or min_t_element
                or max_t_element
                or wx_element
            )

            if main_element is None:
                continue

            main_times = main_element.get(
                "Time",
                []
            )

            # ====================================================
            # 每個時間
            # ====================================================

            for i in range(len(main_times)):

                time_data = main_times[i]

                start_time = time_data.get(
                    "StartTime"
                )

                end_time = time_data.get(
                    "EndTime"
                )

                if start_time is None:
                    continue

                # ------------------------------------------------
                # 時間轉換
                # ------------------------------------------------

                try:

                    start_time = pd.to_datetime(
                        start_time
                    )

                except Exception:

                    continue

                try:

                    end_time = (
                        pd.to_datetime(end_time)
                        if end_time
                        else None
                    )

                except Exception:

                    end_time = None

                # ------------------------------------------------
                # 取得各項資料
                # ------------------------------------------------

                pop_value = get_element_value(
                    pop_element,
                    i,
                    "ProbabilityOfPrecipitation"
                )

                min_t = get_element_value(
                    min_t_element,
                    i,
                    "MinTemperature"
                )

                max_t = get_element_value(
                    max_t_element,
                    i,
                    "MaxTemperature"
                )

                rh = get_element_value(
                    rh_element,
                    i,
                    "RelativeHumidity"
                )

                ws = get_element_value(
                    ws_element,
                    i,
                    "WindSpeed"
                )

                beaufort = get_element_value(
                    beaufort_element,
                    i,
                    "BeaufortScale"
                )

                min_at = get_element_value(
                    min_at_element,
                    i,
                    "MinApparentTemperature"
                )

                max_at = get_element_value(
                    max_at_element,
                    i,
                    "MaxApparentTemperature"
                )

                wx = get_element_value(
                    wx_element,
                    i,
                    "Weather"
                )

                uvi = get_element_value(
                    uvi_element,
                    i,
                    "UVIndex"
                )

                # ------------------------------------------------
                # 加入資料
                # ------------------------------------------------

                weather_rows.append({

                    "county": county,

                    "location": location_name,

                    "startTime": start_time,

                    "endTime": end_time,

                    "pop12h": pop_value,

                    "MinT": min_t,

                    "MaxT": max_t,

                    "RH": rh,

                    "WS": ws,

                    "Beaufort scale": beaufort,

                    "MinAT": min_at,

                    "MaxAT": max_at,

                    "Wx": wx,

                    "UVI_value": uvi
                })

        # ========================================================
        # 建立 DataFrame
        # ========================================================

        if not weather_rows:

            logger.error(
                f"{county} 沒有取得任何有效天氣資料"
            )

            return None

        weather_df = pd.DataFrame(
            weather_rows
        )

        logger.info(
            f"{county} 天氣資料取得成功："
            f"{len(weather_df)} 筆"
        )

        return weather_df

    except requests.RequestException as e:

        logger.error(
            f"{county} API 網路錯誤：{e}"
        )

        return None

    except Exception as e:

        logger.exception(
            f"{county} 天氣資料發生錯誤：{e}"
        )

        return None


# ============================================================
# 所有縣市天氣資料存入資料庫
# ============================================================

def df_to_database():

    engine = create_db_engine()

    all_data = []

    for county in COUNTY_CODES:

        logger.info(
            f"========== {county} =========="
        )

        df = get_weather_data(county)

        if df is None or df.empty:

            logger.warning(
                f"{county} 沒有資料，跳過"
            )

            continue

        all_data.append(df)

    if not all_data:

        logger.error(
            "所有縣市天氣資料都取得失敗"
        )

        return None

    final_df = pd.concat(
        all_data,
        ignore_index=True
    )

    try:

        final_df.to_sql(
            "all_weather_data",
            engine,
            if_exists="replace",
            index=False
        )

        logger.info(
            f"所有縣市天氣資料儲存成功："
            f"{len(final_df)} 筆"
        )

        return final_df

    except Exception as e:

        logger.exception(
            f"儲存天氣資料失敗：{e}"
        )

        return None
# ============================================================
# 天氣資料庫讀取
# ============================================================
def get_weather_data_from_database(county):

    validate_county(county)

    engine = create_db_engine()

    try:

        df = pd.read_sql_table(
            "all_weather_data",
            engine
        )

        county_data = df[
            df["county"] == county
        ].copy()

        if county_data.empty:
            return None

        return county_data

    except Exception as e:

        logger.exception(
            f"從資料庫取得 {county} 天氣資料失敗：{e}"
        )

        return None
# ============================================================
# 警特報
# ============================================================

def get_warning_data():

    url = (
        "https://opendata.cwa.gov.tw/"
        "api/v1/rest/datastore/W-C0033-001"
    )

    params = {
        "Authorization": get_cwa_api_key()
    }

    try:

        logger.info("開始取得警特報資料")

        response = requests.get(
            url,
            params=params,
            timeout=30
        )

        if response.status_code != 200:

            logger.error(
                f"警特報 API 失敗："
                f"{response.status_code}"
            )

            return None

        data = response.json()

        locations = (
            data
            .get("records", {})
            .get("location", [])
        )

        warning_rows = []

        for location in locations:

            location_name = location.get(
                "locationName"
            )

            hazards = (
                location
                .get("hazardConditions", {})
                .get("hazards", [])
            )

            # 沒有警特報
            if not hazards:

                warning_rows.append({

                    "location": location_name,

                    "phenomena": None,

                    "startTime": None,

                    "endTime": None

                })

                continue

            # 有警特報
            for hazard in hazards:

                info = hazard.get(
                    "info",
                    {}
                )

                valid_time = hazard.get(
                    "validTime",
                    {}
                )

                start_time = valid_time.get(
                    "startTime"
                )

                end_time = valid_time.get(
                    "endTime"
                )

                warning_rows.append({

                    "location": location_name,

                    "phenomena": info.get(
                        "phenomena"
                    ),

                    "startTime": (
                        pd.to_datetime(start_time)
                        if start_time
                        else None
                    ),

                    "endTime": (
                        pd.to_datetime(end_time)
                        if end_time
                        else None
                    )

                })

        warning_df = pd.DataFrame(
            warning_rows,
            columns=[
                "location",
                "phenomena",
                "startTime",
                "endTime"
            ]
        )

        engine = create_db_engine()

        warning_df.to_sql(
            "warning_data",
            engine,
            if_exists="replace",
            index=False
        )

        logger.info(
            f"警特報資料儲存成功："
            f"{len(warning_df)} 筆"
        )

        return warning_df

    except Exception as e:

        logger.exception(
            f"取得警特報失敗：{e}"
        )

        return None


# ============================================================
# 地震
# ============================================================

def get_earthquake_data():

    url = (
        "https://opendata.cwa.gov.tw/"
        "api/v1/rest/datastore/E-A0015-001"
    )

    params = {
        "Authorization": get_cwa_api_key()
    }

    try:

        logger.info("開始取得地震資料")

        response = requests.get(
            url,
            params=params,
            timeout=30
        )

        if response.status_code != 200:

            logger.error(
                f"地震 API 失敗："
                f"{response.status_code}"
            )

            return None

        data = response.json()

        records = (
            data
            .get("records", {})
            .get("Earthquake", [])
        )

        earthquake_rows = []

        for record in records:

            info = record.get(
                "EarthquakeInfo",
                {}
            )

            origin_time = info.get(
                "OriginTime"
            )

            magnitude = (
                info
                .get("EarthquakeMagnitude", {})
                .get("MagnitudeValue")
            )

            report_color = record.get(
                "ReportColor"
            )

            shaking_area = (
                record
                .get("Intensity", {})
                .get("ShakingArea", [])
            )

            for area in shaking_area:

                earthquake_rows.append({

                    "時間": (
                        pd.to_datetime(origin_time)
                        if origin_time
                        else None
                    ),

                    "芮氏規模": magnitude,

                    "區域": area.get(
                        "CountyName"
                    ),

                    "震度": area.get(
                        "AreaIntensity"
                    ),

                    "震度顏色": report_color

                })

        earthquake_df = pd.DataFrame(
            earthquake_rows,
            columns=[
                "時間",
                "芮氏規模",
                "區域",
                "震度",
                "震度顏色"
            ]
        )

        engine = create_db_engine()

        earthquake_df.to_sql(
            "earthquake_data",
            engine,
            if_exists="replace",
            index=False
        )

        logger.info(
            f"地震資料儲存成功："
            f"{len(earthquake_df)} 筆"
        )

        return earthquake_df

    except Exception as e:

        logger.exception(
            f"取得地震資料失敗：{e}"
        )

        return None


# ============================================================
# 商品資料
# ============================================================

def load_product_data():

    if not PRODUCT_CSV_PATH.exists():

        logger.error(
            f"找不到商品 CSV："
            f"{PRODUCT_CSV_PATH}"
        )

        return None

    try:

        # --------------------------------------------------------
        # 嘗試 UTF-8
        # --------------------------------------------------------

        try:

            w_p = pd.read_csv(
                PRODUCT_CSV_PATH,
                encoding="utf-8-sig"
            )

        except UnicodeDecodeError:

            w_p = pd.read_csv(
                PRODUCT_CSV_PATH,
                encoding="Big5"
            )

        # --------------------------------------------------------
        # 欄位名稱
        # --------------------------------------------------------

        if len(w_p.columns) == len(PRODUCT_COLUMNS):

            w_p.columns = PRODUCT_COLUMNS

        else:

            logger.warning(
                "商品 CSV 欄位數量與預期不同。"
            )

            logger.warning(
                f"目前欄位：{list(w_p.columns)}"
            )

        # --------------------------------------------------------
        # 存入 SQLite
        # --------------------------------------------------------

        engine = create_db_engine()

        w_p.to_sql(
            "df_weather_product",
            engine,
            if_exists="replace",
            index=False
        )

        logger.info(
            f"商品資料載入成功："
            f"{len(w_p)} 筆"
        )

        return w_p

    except Exception as e:

        logger.exception(
            f"商品資料讀取失敗：{e}"
        )

        return None


# ============================================================
# 安全文字搜尋
# ============================================================

def contains_weather(series, keyword):

    return (
        series
        .fillna("")
        .astype(str)
        .str.contains(
            keyword,
            na=False,
            regex=False
        )
    )


# ============================================================
# 蒲福風級 >= 6
# ============================================================

def beaufort_greater_equal_6(series):

    def check(value):

        if value is None:
            return False

        value = str(value).strip()

        if value == "":
            return False

        # 例如：>= 6
        if value.startswith(">="):

            number = safe_float(
                value.replace(">=", "").strip()
            )

            return (
                number is not None
                and number >= 6
            )

        # 例如：6
        number = safe_float(value)

        return (
            number is not None
            and number >= 6
        )

    return series.apply(check)


# ============================================================
# 商品推薦
# ============================================================

def recommend_product(county, area):

    validate_county(county)

    engine = create_db_engine()

    try:

        # ========================================================
        # 讀取天氣資料
        # ========================================================

        try:

            all_weather_data = pd.read_sql_table(
                "all_weather_data",
                engine
            )

        except Exception:

            raise HTTPException(
                status_code=500,
                detail=(
                    "資料庫沒有 all_weather_data，"
                    "請先重新啟動 API。"
                )
            )

        # ========================================================
        # 篩選縣市與地區
        # ========================================================

        area_data = all_weather_data[
            (
                all_weather_data["location"]
                == area
            )
            &
            (
                all_weather_data["county"]
                == county
            )
        ].copy()

        if area_data.empty:

            raise HTTPException(
                status_code=400,
                detail=(
                    f"{county} 找不到「{area}」的資料。"
                )
            )

        # ========================================================
        # 讀取商品
        # ========================================================

        w_p = load_product_data()

        if w_p is None:

            raise HTTPException(
                status_code=500,
                detail="商品資料讀取失敗。"
            )

        # ========================================================
        # 數值轉換
        # ========================================================

        min_t = pd.to_numeric(
            area_data["MinT"],
            errors="coerce"
        )

        max_t = pd.to_numeric(
            area_data["MaxT"],
            errors="coerce"
        )

        uvi = pd.to_numeric(
            area_data["UVI_value"],
            errors="coerce"
        )

        # ========================================================
        # 天氣條件
        # ========================================================

        conditions = {

            "下雨":
                contains_weather(
                    area_data["Wx"],
                    "雨"
                ),

            "低溫":
                min_t <= 15,

            "高溫":
                max_t >= 28,

            "強風":
                beaufort_greater_equal_6(
                    area_data["Beaufort scale"]
                ),

            "紫外線":
                uvi >= 6
        }

        # ========================================================
        # 結果
        # ========================================================

        result = {
            "weather": {},
            "warnings": {},
            "earthquakes": {}
        }

        # ========================================================
        # 天氣推薦
        # ========================================================

        recommended_weather = []

        matching_conditions = []

        for category, condition in conditions.items():

            if condition.any():

                matching_conditions.append(
                    category
                )

                # ------------------------------------------------
                # 符合條件的天氣
                # ------------------------------------------------

                matched_df = area_data[
                    condition
                ].copy()

                result["weather"][
                    category
                ] = dataframe_to_records(
                    matched_df
                )

                # ------------------------------------------------
                # 找商品
                # ------------------------------------------------

                products = w_p[
                    contains_weather(
                        w_p["Weather_Type"],
                        category
                    )
                ].copy()

                result["weather"][
                    f"{category}_products"
                ] = dataframe_to_records(
                    products
                )

                if not products.empty:

                    recommended_weather.append(
                        products
                    )

            else:

                result["weather"][
                    category
                ] = (
                    f"一週內沒有{category}"
                )

                result["weather"][
                    f"{category}_products"
                ] = []

        # --------------------------------------------------------
        # 符合的天氣條件
        # --------------------------------------------------------

        result["weather"][
            "matching_conditions"
        ] = matching_conditions

        # --------------------------------------------------------
        # 全部推薦商品
        # --------------------------------------------------------

        if recommended_weather:

            all_products = pd.concat(
                recommended_weather,
                ignore_index=True
            ).drop_duplicates()

            result["weather"][
                "all_recommended_products"
            ] = dataframe_to_records(
                all_products
            )

        else:

            result["weather"][
                "all_recommended_products"
            ] = []

        # ========================================================
        # 警特報
        # ========================================================

        warning_categories = {

            "濃霧": "霧",

            "大雨": "雨",

            "豪雨": "雨",

            "大豪雨": "雨",

            "超大豪雨": "雨",

            "陸上強風": "強風",

            "海上陸上颱風": "颱風"
        }

        try:

            warning_df = pd.read_sql_query(
                text("""
                    SELECT *
                    FROM warning_data
                    WHERE location = :county
                """),
                engine,
                params={
                    "county": county
                }
            )

        except Exception:

            warning_df = pd.DataFrame(
                columns=[
                    "location",
                    "phenomena",
                    "startTime",
                    "endTime"
                ]
            )

        matching_warning_conditions = []

        recommended_warning = []

        if (
            not warning_df.empty
            and warning_df["phenomena"]
            .notna()
            .any()
        ):

            phenomena = (
                warning_df["phenomena"]
                .fillna("")
                .astype(str)
            )

            for category, weather_type in (
                warning_categories.items()
            ):

                condition = phenomena.str.contains(
                    category,
                    na=False,
                    regex=False
                )

                if condition.any():

                    matching_warning_conditions.append(
                        category
                    )

                    matched_warning = (
                        warning_df[condition]
                    )

                    result["warnings"][
                        category
                    ] = dataframe_to_records(
                        matched_warning
                    )

                    products = w_p[
                        contains_weather(
                            w_p["Weather_Type"],
                            weather_type
                        )
                    ].copy()

                    result["warnings"][
                        f"{category}_products"
                    ] = dataframe_to_records(
                        products
                    )

                    if not products.empty:

                        recommended_warning.append(
                            products
                        )

        # --------------------------------------------------------
        # 警特報沒有資料
        # --------------------------------------------------------

        if not matching_warning_conditions:

            result["warnings"]["none"] = (
                f"{county} 沒有發布警特報。"
            )

        # --------------------------------------------------------
        # 警特報符合條件
        # --------------------------------------------------------

        result["warnings"][
            "matching_conditions"
        ] = matching_warning_conditions

        # --------------------------------------------------------
        # 警特報推薦商品
        # --------------------------------------------------------

        if recommended_warning:

            all_warning_products = pd.concat(
                recommended_warning,
                ignore_index=True
            ).drop_duplicates()

            result["warnings"][
                "all_recommended_products"
            ] = dataframe_to_records(
                all_warning_products
            )

        else:

            result["warnings"][
                "all_recommended_products"
            ] = []

        # ========================================================
        # 地震
        # ========================================================

        try:

            earthquake_df = pd.read_sql_table(
                "earthquake_data",
                engine
            )

        except Exception:

            earthquake_df = pd.DataFrame(
                columns=[
                    "時間",
                    "芮氏規模",
                    "區域",
                    "震度",
                    "震度顏色"
                ]
            )

        county_df = earthquake_df[
            earthquake_df["區域"] == county
        ].copy()

        if not county_df.empty:

            county_df["時間"] = pd.to_datetime(
                county_df["時間"],
                errors="coerce"
            )

            current_date = pd.Timestamp.now()

            past_two_weeks = county_df[
                county_df["時間"]
                >=
                current_date
                -
                pd.DateOffset(weeks=2)
            ].copy()

        else:

            past_two_weeks = pd.DataFrame()

        # --------------------------------------------------------
        # 近兩週沒有地震
        # --------------------------------------------------------

        if past_two_weeks.empty:

            result["earthquakes"]["none"] = (
                "近兩週沒有地震"
            )

            result["earthquakes"]["products"] = []

        else:

            result["earthquakes"]["recent"] = (
                dataframe_to_records(
                    past_two_weeks
                )
            )

            earthquake_products = w_p[
                contains_weather(
                    w_p["Weather_Type"],
                    "地震"
                )
            ]

            result["earthquakes"][
                "products"
            ] = dataframe_to_records(
                earthquake_products
            )

        # ========================================================
        # JSON 安全處理
        # ========================================================

        return sanitize_for_json(result)

    except HTTPException:

        raise

    except Exception as e:

        logger.exception(
            f"recommend_product 發生錯誤：{e}"
        )

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )


# ============================================================
# FastAPI Lifespan
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):

    logger.info(
        "========== API 啟動 =========="
    )

    # --------------------------------------------------------
    # 天氣
    # --------------------------------------------------------

    logger.info(
        "開始預先載入天氣資料..."
    )

    try:

        weather_df = df_to_database()

        if weather_df is not None:

            logger.info(
                f"天氣資料載入完成："
                f"{len(weather_df)} 筆"
            )

        else:

            logger.warning(
                "天氣資料載入失敗。"
            )

    except Exception as e:

        logger.exception(
            f"天氣資料載入錯誤：{e}"
        )

    # --------------------------------------------------------
    # 地震
    # --------------------------------------------------------

    logger.info(
        "開始下載地震資料..."
    )

    try:

        earthquake_df = get_earthquake_data()

        if earthquake_df is not None:

            logger.info(
                f"地震資料載入完成："
                f"{len(earthquake_df)} 筆"
            )

    except Exception as e:

        logger.exception(
            f"地震資料載入錯誤：{e}"
        )

    # --------------------------------------------------------
    # 警特報
    # --------------------------------------------------------

    logger.info(
        "開始下載警特報..."
    )

    try:

        warning_df = get_warning_data()

        if warning_df is not None:

            logger.info(
                f"警特報資料載入完成："
                f"{len(warning_df)} 筆"
            )

    except Exception as e:

        logger.exception(
            f"警特報資料載入錯誤：{e}"
        )

    # --------------------------------------------------------
    # 商品
    # --------------------------------------------------------

    logger.info(
        "開始載入商品資料..."
    )

    try:

        load_product_data()

    except Exception as e:

        logger.exception(
            f"商品資料載入錯誤：{e}"
        )

    logger.info(
        "========== 所有資料載入完成 =========="
    )

    yield

    logger.info(
        "========== API 關閉 =========="
    )


# ============================================================
# FastAPI
# ============================================================

app = FastAPI(
    title="氣象 FastAPI",
    description="天氣、警特報、地震與商品推薦 API",
    version="2.0.0",
    lifespan=lifespan
)


# ============================================================
# 首頁
# ============================================================

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

app = FastAPI(title="Weather API System")


@app.get(
    "/",
    response_class=HTMLResponse,
    summary="API 首頁與入口導覽",
    description="提供系統主要 Endpoints 的快速連結與說明"
)
async def hello():
    return """
    <html>
        <head>
            <title>Weather API</title>
        </head>

        <body>
            <h1>Weather API</h1>

            <h2>API Endpoints</h2>

            <h3>查詢縣市天氣</h3>
            <p>
                <a href="/get_weather_data/臺北市">
                    /get_weather_data/{county}
                </a>
            </p>
            <p>範例：/get_weather_data/臺北市</p>

            <h3>查詢區域天氣</h3>
            <p>
                <a href="/get_weather_data/臺北市/信義區">
                    /get_weather_data/{county}/{area}
                </a>
            </p>
            <p>範例：/get_weather_data/臺北市/信義區</p>

            <h3>查詢警特報</h3>
            <p>
                <a href="/get_warning_data">
                    /get_warning_data
                </a>
            </p>

            <h3>查詢地震</h3>
            <p>
                <a href="/get_earthquake_data">
                    /get_earthquake_data
                </a>
            </p>

            <h3>商品推薦</h3>
            <p>
                <a href="/recommend_product/臺北市/信義區">
                    /recommend_product/{county}/{area}
                </a>
            </p>
            <p>範例：/recommend_product/臺北市/信義區</p>

            <h3>Swagger UI</h3>
            <p>
                <a href="/docs">/docs</a>
            </p>

        </body>
    </html>
    """

# ============================================================
# 查詢天氣資料 API（同時支援「縣市」與「縣市/區域」）
# ============================================================
@app.get("/get_weather_data/{county}/{area}")
@app.get("/get_weather_data/{county}")
async def get_weather_data_endpoint(
    county: str, 
    area: str | None = None  # area 設為選填（預設為 None）
):
    # 1. 驗證縣市名稱
    validate_county(county)

    # 2. 從 SQLite 撈出該縣市所有資料
    df = get_weather_data_from_database(county)

    if df is None or df.empty:
        raise HTTPException(
            status_code=404,
            detail=f"資料庫找不到 {county} 的天氣資料。"
        )

    # 3. 如果使用者有傳入 area（例如：左營區），就進行篩選
    if area:
        df = df[df["location"] == area].copy()

        if df.empty:
            raise HTTPException(
                status_code=404,
                detail=f"在 {county} 中找不到「{area}」的天氣資料。"
            )

    # 4. 回傳結果
    return dataframe_to_records(df)

# ============================================================
# 警特報 API
# ============================================================

@app.get("/get_warning_data")
async def get_warning_data_endpoint():

    df = get_warning_data()

    if df is None:

        raise HTTPException(
            status_code=500,
            detail="警特報資料取得失敗。"
        )

    return dataframe_to_records(df)


# ============================================================
# 地震 API
# ============================================================

@app.get("/get_earthquake_data")
async def get_earthquake_data_endpoint():

    df = get_earthquake_data()

    if df is None:

        raise HTTPException(
            status_code=500,
            detail="地震資料取得失敗。"
        )

    return dataframe_to_records(df)


# ============================================================
# 商品推薦 API
# ============================================================

@app.get("/recommend_product/{county}/{area}")
async def recommend_product_endpoint(
    county: str,
    area: str
):

    return recommend_product(
        county,
        area
    )


# ============================================================
# 執行
# ============================================================

if __name__ == "__main__":

    uvicorn.run(
        "weather_recommend:app",
        host="127.0.0.1",
        port=8000,
        reload=False
    )