"""Запуск: python analysis.py "autokz2019 (1).csv"  (Python 3.11+, pandas 3).
Результаты сохраняются в текущей папке. Для повторного чтения используйте read_clean().
"""
from pathlib import Path
import sys
import pandas as pd

CENTER = "Меркур Авто"
CATEGORIES = ["fuel", "transmission", "drive", "segment_2013", "class_2013"]
MONTHS = "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь".split()
COUNTRIES = dict(zip(
    "Германия|США|Австрия|Республика Казахстан|Российская Федерация|Корея|Япония|Таиланд|Китай|UK|Узбекистан|Венгрия|Турция|Испания|Нидерланды|Польша|Швеция|Белоруссия|Бельгия".split("|"),
    "DEU USA AUT KAZ RUS KOR JPN THA CHN GBR UZB HUN TUR ESP NLD POL SWE BLR BEL".split(), strict=True))
ALIASES = {
    "Mercur Auto": CENTER, "Mercur Autos": CENTER,
    "Каспиан Моторс": "Caspian Motors", "Автокапитал": "Autokapital",
    "ММС Рус": "MMC RUS", "Ravon Motors Kazakstan": "Равон Моторс Казахстан",
    "Хино Моторс Казахстан": "Hino Motors"
}
DROP = ["Наименование дилерского центра", "Форма расчета", "Сегмент",
        "Сегментация Eng", "Локализация производства", "Тип клиента", "Модификация"]
NAMES = dict(zip(
    "Год|Месяц|Компания|Бренд|Модель|Год выпуска|Страна-производитель|Вид топлива|Объём двиг, л,|Коробка передач|Тип привода|Регион|Количество|Цена, USD|Продажа, USD|Область|Сегментация 2013|Класс 2013".split("|"),
    "year month company brand model production_year country fuel engine_l transmission drive region quantity price_usd total_usd area segment_2013 class_2013".split(), strict=True))


def clean(raw):
    # Сравниваем все исходные поля до удаления сведений, различающих операции.
    df = raw.dropna(how="all").drop_duplicates().drop(columns=DROP).rename(columns=NAMES)
    for col in df.select_dtypes(include=["object", "string"]):
        df[col] = df[col].str.strip().str.replace(r"\s+", " ", regex=True)
    for col in ["quantity", "price_usd", "total_usd"]:
        df[col] = pd.to_numeric(df[col])
    missing = df.quantity.isna()
    assert df.loc[missing, "total_usd"].eq(0).all()
    df = df.loc[~missing].copy()
    df["quantity"] = df.quantity.astype("Int64")
    assert (df.quantity * df.price_usd - df.total_usd).abs().max() < 0.01
    df["company"] = df.company.replace(ALIASES)
    df["country"] = df.country.map(COUNTRIES)
    assert df.country.notna().all()
    for col in ["area", "region"]:
        df[col] = df[col].str.title()
    df["production_year"] = pd.to_numeric(df.production_year.str.replace("\u00a0", "").str.replace(" ", "")).astype("Int64")
    month = df.pop("month").map(dict(zip(MONTHS, range(1, 10))))
    date = pd.to_datetime(dict(year=df.pop("year"), month=month, day=1))
    df.insert(0, "sale_date", date + pd.offsets.MonthEnd(0))
    assert df.sale_date.dt.is_month_end.all()

    # У части Renault объём и коробка записаны на одну колонку левее.
    shifted = df.brand.eq("Renault") & df.fuel.isin(["2", "1,6"])
    df.loc[shifted, "transmission"] = df.loc[shifted, "engine_l"]
    df.loc[shifted, "engine_l"] = df.loc[shifted, "fuel"]
    df["fuel"] = df.fuel.str.lower().map({
        "бензин": "F", "дизель": "D", "электро": "E", "электричество": "E", "гибрид": "HYB"})
    volume = df.engine_l.str.replace(",", ".").str.extract(r"^(\d+(?:\.\d+)?)", expand=False)
    df["engine_l"] = pd.to_numeric(volume)
    df.loc[df.brand.eq("Chevrolet") & df.model.eq("Niva"), "engine_l"] = 1.7
    # Для электромобилей литраж неприменим. Мощность и ёмкость не переводим в литры.
    df.loc[df.fuel.eq("E") | df.engine_l.eq(0), "engine_l"] = None
    # Единичное значение Polo 8,7 л не подтверждено, точный объём неизвестен.
    df.loc[df.model.eq("Polo") & df.engine_l.eq(8.7), "engine_l"] = None
    assert df.engine_l.dropna().between(0.5, 16).all()
    drive = df.drive.str.upper().str.replace(" ", "").str.replace("Х", "X")
    groups = {"4WD": "4WD AWD QUATTRO ПОЛНЫЙ 4X4 4MOTION",
              "2WD": "2WD 4X2 4X2.2", "FWD": "FWD FF ПЕРЕДНИЙ ПЕРЕДНИЙ(FF)",
              "RWD": "RWD ЗАДНИЙ"}
    df["drive"] = drive.map({v: k for k, values in groups.items() for v in values.split()})
    gear = df.transmission.str.upper().str.translate(str.maketrans("АМТ", "AMT"))
    gear = gear.str.replace(r"[ /]", "", regex=True)
    manual = gear.str.fullmatch(r"\d*M[T]?|MКПП?|MЕХ\.", na=False)
    auto = gear.str.contains(r"AT|AКП|TRONIC|DSG|DCT|PDK|CVT|POWERSHIFT|AMT|РЕДУКТОР|^\d+A$", na=False)
    auto |= gear.eq("8") & df.model.eq("Cayenne")
    df["transmission"] = pd.Series(index=df.index, dtype="str")
    df.loc[manual, "transmission"] = "Механика"
    df.loc[auto, "transmission"] = "Автомат"
    # После сокращения набора полей разные сделки могут выглядеть одинаково.
    # Храним номер исходной записи для аудита.
    df.insert(0, "source_row", df.index + 2)
    return df.astype(dict.fromkeys(CATEGORIES, "category")).sort_values(["sale_date", "source_row"])


def read_clean(path="autokz_clean.csv"):
    types = dict.fromkeys(CATEGORIES, "category")
    types.update(production_year="Int64", quantity="Int64", model="str")
    return pd.read_csv(path, parse_dates=["sale_date"], dtype=types)


def analyze(df):
    market = df[df.region != "Экспорт"]
    center = market[market.company == CENTER]
    for data in [market, center]:
        units = data.quantity.sum()
        print(len(data), units, data.total_usd.sum(), data.total_usd.sum()/units)
        sold = data[data.quantity > 0]
        print(sold.loc[sold.index.repeat(sold.quantity), ["price_usd", "engine_l"]].describe())
    for col in ["sale_date", "brand", "model", "region", "segment_2013", "fuel",
                "transmission", "production_year", "drive", "company"]:
        def counts(data):
            return data.groupby(col, observed=True, dropna=False).quantity.sum()
        table = pd.DataFrame({"market": counts(market), "center": counts(center)}).fillna(0)
        table["share_pct"] = 100 * table.center / table.market
        table = table.sort_values("market", ascending=False)
        print(pd.concat([table.head(10), table[table.center > 0].nlargest(6,"center")]).loc[lambda t: ~t.index.duplicated()].round(2))
    print(center.groupby("brand").agg({"quantity":"sum","total_usd":"sum"}))
    print(pd.crosstab(center.sale_date, center.brand, values=center.quantity, aggfunc="sum"))
    print(df.isna().sum())


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv)>1 else Path("autokz2019 (1).csv")
    raw = pd.read_csv(path, sep=";", decimal=",", low_memory=False)
    print(raw.shape, raw.dtypes, raw.isna().sum(), raw.duplicated().sum())
    domestic = raw[raw["Регион"] != "ЭКСПОРТ"]
    print("До удаления повторов", domestic["Количество"].sum(),
          domestic.loc[domestic["Компания"].replace(ALIASES)==CENTER, "Количество"].sum())
    result = clean(raw)
    # Проверяем границы учёта компании до окончательного исключения названия точки.
    rows = raw.loc[result.index]
    other = rows[(rows["Компания"] == "Volkswagen Group Rus") &
                 rows["Наименование дилерского центра"].str.startswith("Mercur Auto")]
    print("Volkswagen Group Rus в точках Mercur Auto", other.groupby("Месяц").Количество.sum())
    result.to_csv("autokz_clean.csv", index=False, encoding="utf-8-sig")
    check = read_clean()
    assert check.source_row.is_unique and len(check) == len(result)
    print(check.shape, check.quantity.sum())
    analyze(check)

