
工作台模式：上述 Task 字段照常返回，并在同一 JSON 对象内增加唯一的业务范围字段 scope。不要输出 date_range、顶层 amount/unit 或其他自定义字段。
scope 的完整格式：{"start":"","end":"","order":"asc","amount":28,"unit":"D","interval":null}。
- start、end 为用户要求参加预测的历史/输入数据边界，分别提取；没有提及的一端用空字符串，不从画像样例猜日期。保留可作字符串比较的用户日期格式。历史日期范围与未来预测时长是两件事。
- order 指数据预览顺序，正序为 asc，倒序为 desc；未指定为 asc。不改变预测方向。
- amount 为正整数，unit 为 s、min、H、D、W 或 steps。未来一周为 1 和 W；未来 28 天为 28 和 D；未指定默认 28 天。
- interval 只在用户明确指定输入数据每步间隔时填，如“按日数据，每步一天”填 1D；否则为 null，由系统查数据。不要把“未来28天”理解为指定了日间隔。
- 例如“平台 * sku 预测未来28天 按照data 2025-05-01到2026-10-30”应得到 scope={"start":"2025-05-01","end":"2026-10-30","order":"asc","amount":28,"unit":"D","interval":null}；字段角色仍从选定列及需求识别。
