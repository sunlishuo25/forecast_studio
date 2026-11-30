from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
import pandas as pd


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Cleaning(Strict):
    column: str
    op: Literal["strip_unit", "negative_to_nan", "negative_to_zero", "clip_iqr", "ffill", "zero", "keep_missing"]


class Task(Strict):
    time_col: str
    need_sort: bool
    granularity: str = Field(pattern=r"^[1-9]\d{0,4}(min|s|H|D|W)$")
    id_col: str | list[str] | None
    target_cols: list[str] = Field(min_length=1)
    past_covariates: list[str]
    known_future_covariates: list[str]
    prediction_length: int = Field(ge=1, le=2048)
    cleaning_ops: list[Cleaning]

    @property
    def step(self):
        return pd.Timedelta(self.granularity.replace("H", "h").replace("W", "w"))

    def check(self, columns):
        values = self.target_cols + self.past_covariates + self.known_future_covariates
        ids = self.id_col if isinstance(self.id_col, list) else ([self.id_col] if self.id_col else [])
        roles = [self.time_col] + ids + values
        if len(roles) != len(set(roles)) or set(roles) - set(columns):
            raise ValueError("字段角色重复或列名不存在")
        if any(op.column not in values for op in self.cleaning_ops):
            raise ValueError("清洗字段必须属于目标或协变量")
        return self


class Settings(Strict):
    batch_size: int = Field(64, ge=1, le=256)
    context_length: int | None = Field(None, ge=2)
    prediction_length: int | None = Field(None, ge=1, le=2048)
    inference_mode: Literal["direct", "recursive"] = "direct"
    quantile_levels: list[float] = Field(default_factory=lambda: [0.1, 0.5, 0.8, 0.9])
    cross_learning: bool = False

    @model_validator(mode="after")
    def levels(self):
        q = self.quantile_levels
        if 0.5 not in q or sorted(set(q)) != q or any(not 0 < x < 1 for x in q):
            raise ValueError("分位数须在 (0,1) 内递增、无重复，且包含 0.5")
        return self
