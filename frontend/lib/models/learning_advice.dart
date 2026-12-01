/// 单技能学习建议，字段与 `POST /api/v1/learning-advice` 的 data 一致（api_spec §3.9）。
///
/// `source` 是后端如实回报的来源：`ai` 表示大模型实时生成，
/// `fallback` 表示未配置密钥或调用失败后降级为规则建议——界面要展示这个区别，
/// 不能把规则文案包装成 AI 输出。
class LearningAdvice {
  const LearningAdvice({required this.advice, required this.source, this.model});

  final String advice;
  final String source;
  final String? model;

  bool get fromAi => source == 'ai';

  String get sourceLabel => fromAi ? 'AI 生成' : '规则建议 · 未配置 AI 密钥';

  factory LearningAdvice.fromJson(Map<String, dynamic> json) => LearningAdvice(
        advice: json['advice'] as String? ?? '',
        source: json['source'] as String? ?? 'fallback',
        model: json['model'] as String?,
      );
}
