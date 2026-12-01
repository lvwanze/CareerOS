/// 单条学习进步记录：日期 + 时长 + 形式 + 文字笔记 + 相关链接，本地长期保存。
class SkillLogEntry {
  const SkillLogEntry({
    required this.date,
    required this.minutes,
    required this.activity,
    this.note,
    this.links = const <String>[],
  });

  /// yyyy-mm-dd
  final String date;
  final int minutes;
  final String activity;
  final String? note;

  /// 浏览过的网址 / 资源链接，按用户粘贴顺序保存。
  final List<String> links;

  factory SkillLogEntry.fromJson(Map<String, dynamic> json) => SkillLogEntry(
        date: json['date'] as String? ?? '',
        minutes: (json['minutes'] as num?)?.toInt() ?? 0,
        activity: json['activity'] as String? ?? '其他',
        note: json['note'] as String?,
        links: (json['links'] as List<dynamic>? ?? const <dynamic>[])
            .whereType<String>()
            .map((link) => link.trim())
            .where((link) => link.isNotEmpty)
            .toList(),
      );

  Map<String, dynamic> toJson() => <String, dynamic>{
        'date': date,
        'minutes': minutes,
        'activity': activity,
        if (note != null && note!.isNotEmpty) 'note': note,
        if (links.isNotEmpty) 'links': links,
      };
}

const List<String> skillLogActivities = <String>[
  '课程学习',
  '动手练习',
  '项目实践',
  '阅读文档',
  '其他',
];

String _two(int value) => value.toString().padLeft(2, '0');

String formatDate(DateTime day) =>
    '${day.year}-${_two(day.month)}-${_two(day.day)}';

/// `MM-dd`，归档卡片上的短日期。
String monthDay(DateTime day) => '${_two(day.month)}-${_two(day.day)}';

/// 本周周一日期（yyyy-mm-dd），周总结按它归档。
String weekStartOf(DateTime day) =>
    formatDate(day.subtract(Duration(days: day.weekday - 1)));

/// 周区间标签，如 `12-01 ~ 12-07`。
String weekRangeLabel(String weekStart) {
  final start = DateTime.parse(weekStart);
  final end = start.add(const Duration(days: 6));
  return '${monthDay(start)} ~ ${monthDay(end)}';
}

/// ISO 8601 周序号（含当年首个周四的那周为第 1 周）。
int isoWeekNumber(DateTime date) {
  final monday = date.subtract(Duration(days: date.weekday - 1));
  final thursday = monday.add(const Duration(days: 3));
  final dayOfYear = thursday.difference(DateTime(thursday.year)).inDays + 1;
  return ((dayOfYear - 1) ~/ 7) + 1;
}

/// 归档编号标签，如 `2026 年第 49 周`。
String weekNumberLabel(String weekStart) {
  final start = DateTime.parse(weekStart);
  final thursday = start.add(const Duration(days: 3));
  return '${thursday.year} 年第 ${isoWeekNumber(start)} 周';
}

/// 记录是否属于 [weekStart]（周一）开始的那一周。
bool isInWeek(SkillLogEntry entry, String weekStart) {
  final start = DateTime.parse(weekStart);
  final end = start.add(const Duration(days: 7));
  final date = DateTime.parse(entry.date);
  return !date.isBefore(start) && date.isBefore(end);
}

/// 按「周一为界」把记录分周归档：键为周一日期，最近的周在前，周内按日期倒序。
Map<String, List<SkillLogEntry>> groupEntriesByWeek(
    List<SkillLogEntry> entries) {
  final grouped = <String, List<SkillLogEntry>>{};
  for (final entry in entries) {
    final date = DateTime.tryParse(entry.date);
    if (date == null) continue;
    (grouped[weekStartOf(date)] ??= <SkillLogEntry>[]).add(entry);
  }
  final starts = grouped.keys.toList()..sort((a, b) => b.compareTo(a));
  return <String, List<SkillLogEntry>>{
    for (final start in starts)
      start: grouped[start]!..sort((a, b) => b.date.compareTo(a.date)),
  };
}
