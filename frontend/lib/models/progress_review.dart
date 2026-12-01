/// 每周进步回顾：周总结 + 下一步目标 + 学习资料（大模型生成或规则降级）。
class ProgressReview {
  const ProgressReview({
    required this.review,
    required this.source,
    required this.count,
    required this.totalMinutes,
    required this.activeDays,
    this.model,
  });

  final String review;
  final String source;
  final int count;
  final int totalMinutes;
  final int activeDays;
  final String? model;

  bool get fromAi => source == 'ai';

  String get sourceLabel => fromAi ? 'AI 生成' : '规则建议 · 未配置 AI 密钥';

  factory ProgressReview.fromJson(Map<String, dynamic> json) => ProgressReview(
        review: json['review'] as String? ?? '',
        source: json['source'] as String? ?? 'fallback',
        count: (json['count'] as num?)?.toInt() ?? 0,
        totalMinutes: (json['total_minutes'] as num?)?.toInt() ?? 0,
        activeDays: (json['active_days'] as num?)?.toInt() ?? 0,
        model: json['model'] as String?,
      );
}
