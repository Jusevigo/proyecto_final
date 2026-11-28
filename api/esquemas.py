from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat


NoNegativo = Annotated[FiniteFloat, Field(ge=0)]
Mes = Annotated[int, Field(ge=1, le=12)]


class CaracteristicasPrediccion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    VOL_HIST_20: NoNegativo
    VOLUMEN_REL_20: NoNegativo
    RANGO_INTRADIA_REL: NoNegativo

    RET_LAG_0: FiniteFloat
    RET_LAG_1: FiniteFloat
    RET_LAG_2: FiniteFloat
    RET_LAG_3: FiniteFloat
    RET_LAG_4: FiniteFloat

    ABS_RET_0: NoNegativo
    ABS_RET_1: NoNegativo

    VOL_HIST_5: NoNegativo
    VOL_HIST_60: NoNegativo
    VOL_RATIO_5_20: NoNegativo

    DIST_SMA_20: FiniteFloat
    DIST_SMA_50: FiniteFloat
    MOM_10: FiniteFloat
    GAP_APERTURA: FiniteFloat

    MES: Mes


class SolicitudPrediccion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    simbolo: Literal["AAPL"]
    fecha_sesion: date
    caracteristicas: CaracteristicasPrediccion