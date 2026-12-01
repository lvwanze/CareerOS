class SkillOption {
  final String skillId;
  final String name;
  final String nameZh;
  final String category;
  final bool usedInKb;
  final String description;

  String get displayName => nameZh.trim().isEmpty ? name : nameZh;

  /// 类别中文名与词表（essential / transferable，见 data_contract §2.3）。
  String get categoryLabel => switch (category) {
        'essential' => '基本技能',
        'transferable' => '跨职能技能',
        _ => category,
      };

  String get categoryHint => switch (category) {
        'essential' => '多数职业都需要的基础能力，如阅读理解、判断决策、动手操作',
        'transferable' => '可以带到不同岗位的方法与素养，如学习策略、沟通、协调',
        _ => '',
      };

  const SkillOption({
    required this.skillId,
    required this.name,
    required this.nameZh,
    required this.category,
    required this.usedInKb,
    this.description = '',
  });

  factory SkillOption.fromJson(Map<String, dynamic> json) {
    return SkillOption(
      skillId: json['skill_id'] as String,
      name: json['name'] as String,
      nameZh: json['name_zh'] as String? ?? json['name'] as String,
      category: json['category'] as String,
      usedInKb: json['used_in_kb'] == true,
      description: (json['description'] as String? ?? '').trim(),
    );
  }
}
