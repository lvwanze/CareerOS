import 'dart:convert';

import 'package:frontend/career_profile.dart';
import 'package:frontend/models/evidence_level.dart';
import 'package:frontend/models/progress_review.dart';
import 'package:frontend/models/skill_log.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// 画像、收藏、技能自评提升记录与学习进步记录的本地持久化。
class ProfileStorage {
  ProfileStorage._(this._prefs);

  static const String _profileKey = 'careeros.profile';
  static const String _savedKey = 'careeros.saved_occupations';
  static const String _historyKey = 'careeros.skill_history';
  static const String _logKey = 'careeros.skill_logs';
  static const String _reviewKey = 'careeros.week_reviews';

  final SharedPreferences _prefs;

  static Future<ProfileStorage> open() async =>
      ProfileStorage._(await SharedPreferences.getInstance());

  CareerProfile? loadProfile() {
    final raw = _prefs.getString(_profileKey);
    if (raw == null || raw.isEmpty) return null;
    final decoded = jsonDecode(raw);
    if (decoded is! Map<String, dynamic>) return null;
    return CareerProfile.fromJson(decoded);
  }

  Future<void> saveProfile(CareerProfile profile) =>
      _prefs.setString(_profileKey, jsonEncode(_profileToJson(profile)));

  List<String> loadSavedOccupations() =>
      _prefs.getStringList(_savedKey) ?? <String>[];

  Future<void> saveOccupation(String occupationId, {required bool saved}) {
    final ids = loadSavedOccupations().toList();
    if (saved) {
      if (!ids.contains(occupationId)) ids.add(occupationId);
    } else {
      ids.remove(occupationId);
    }
    return _prefs.setStringList(_savedKey, ids);
  }

  /// 每项技能的自评变更记录：`{skillId: [{date, from, to}, ...]}`。
  Map<String, List<Map<String, dynamic>>> loadSkillHistory() {
    final raw = _prefs.getString(_historyKey);
    if (raw == null || raw.isEmpty) return <String, List<Map<String, dynamic>>>{};
    final decoded = jsonDecode(raw);
    if (decoded is! Map<String, dynamic>) return <String, List<Map<String, dynamic>>>{};
    return decoded.map((skillId, records) => MapEntry(
          skillId,
          (records as List<dynamic>? ?? <dynamic>[])
              .whereType<Map<String, dynamic>>()
              .toList(),
        ));
  }

  /// 更新单项技能自评并写回画像；技能不在画像里时按默认证据 self 补一条。
  ///
  /// 等级变化会追加一条提升记录（日期 / 原等级 → 新等级），发展树据此
  /// 展示「上次提升」；下一次推荐读取新画像后按新等级重新计算差距。
  Future<CareerProfile?> updateSkillSelfLevel(
    String skillId, {
    required String name,
    required int selfLevel,
  }) async {
    final profile = loadProfile();
    if (profile == null) return null;
    final skills = profile.skills.toList();
    final index = skills.indexWhere((skill) => skill.skillId == skillId);
    final previous = index >= 0 ? skills[index].selfLevel : 0;
    if (index >= 0) {
      skills[index] = skills[index].copyWith(selfLevel: selfLevel);
    } else {
      skills.add(ProfileSkill(
        skillId: skillId,
        name: name,
        selfLevel: selfLevel,
        evidenceLevel: EvidenceLevel.defaultLevel,
      ));
    }
    final updated = profile.copyWith(skills: skills);
    await saveProfile(updated);
    if (previous != selfLevel) {
      final history = loadSkillHistory();
      final records = history[skillId] ?? <Map<String, dynamic>>[];
      records.add(<String, dynamic>{
        'date': DateTime.now().toIso8601String().substring(0, 10),
        'from': previous,
        'to': selfLevel,
      });
      history[skillId] = records;
      await _prefs.setString(_historyKey, jsonEncode(history));
    }
    return updated;
  }

  /// 每项技能的学习进步记录：`{skillId: [{date, minutes, activity, note}, ...]}`，
  /// 与自评提升记录一样长期保存在本机，跨会话不丢。
  Map<String, List<SkillLogEntry>> loadSkillLogs() {
    final raw = _prefs.getString(_logKey);
    if (raw == null || raw.isEmpty) return <String, List<SkillLogEntry>>{};
    final decoded = jsonDecode(raw);
    if (decoded is! Map<String, dynamic>) return <String, List<SkillLogEntry>>{};
    return decoded.map((skillId, records) => MapEntry(
          skillId,
          (records as List<dynamic>? ?? <dynamic>[])
              .whereType<Map<String, dynamic>>()
              .map(SkillLogEntry.fromJson)
              .toList(),
        ));
  }

  /// 追加一条学习记录并写回本机；下次打开发展树即可看到本周统计。
  Future<void> addSkillLog(String skillId, SkillLogEntry entry) {
    final logs = loadSkillLogs();
    final records = logs[skillId] ?? <SkillLogEntry>[];
    records.add(entry);
    logs[skillId] = records;
    return _prefs.setString(
      _logKey,
      jsonEncode(logs.map((skillId, records) => MapEntry(
            skillId,
            records.map((item) => item.toJson()).toList(),
          ))),
    );
  }

  /// 按索引删除一条学习记录（索引以 [loadSkillLogs] 返回的顺序为准）。
  Future<void> removeSkillLogAt(String skillId, int index) {
    final logs = loadSkillLogs();
    final records = logs[skillId];
    if (records == null || index < 0 || index >= records.length) {
      return Future<void>.value();
    }
    records.removeAt(index);
    if (records.isEmpty) {
      logs.remove(skillId);
    } else {
      logs[skillId] = records;
    }
    return _prefs.setString(
      _logKey,
      jsonEncode(logs.map((skillId, records) => MapEntry(
            skillId,
            records.map((item) => item.toJson()).toList(),
          ))),
    );
  }

  /// 每项技能已归档的周总结：`{skillId: {weekStart: {review, source, ...}}}`。
  Map<String, Map<String, Map<String, dynamic>>> loadWeekReviews() {
    final raw = _prefs.getString(_reviewKey);
    if (raw == null || raw.isEmpty) {
      return <String, Map<String, Map<String, dynamic>>>{};
    }
    final decoded = jsonDecode(raw);
    if (decoded is! Map<String, dynamic>) {
      return <String, Map<String, Map<String, dynamic>>>{};
    }
    final result = <String, Map<String, Map<String, dynamic>>>{};
    decoded.forEach((skillId, weeks) {
      if (weeks is! Map<String, dynamic>) return;
      final weekMap = <String, Map<String, dynamic>>{};
      weeks.forEach((weekStart, review) {
        if (review is Map<String, dynamic>) weekMap[weekStart] = review;
      });
      result[skillId] = weekMap;
    });
    return result;
  }

  /// 归档某一技能某一周的周总结，长期保存在本机，跨会话可回显。
  Future<void> saveWeekReview(
    String skillId,
    String weekStart,
    ProgressReview review,
  ) {
    final all = loadWeekReviews();
    final weeks = all[skillId] ?? <String, Map<String, dynamic>>{};
    weeks[weekStart] = <String, dynamic>{
      'review': review.review,
      'source': review.source,
      'model': review.model,
      'count': review.count,
      'total_minutes': review.totalMinutes,
      'active_days': review.activeDays,
      'generated_at': DateTime.now().toIso8601String(),
    };
    all[skillId] = weeks;
    return _prefs.setString(_reviewKey, jsonEncode(all));
  }

  static Map<String, dynamic> _profileToJson(CareerProfile profile) =>
      <String, dynamic>{
        'name': profile.name,
        'target_role': profile.targetRole,
        'experience': profile.experience,
        'weekly_hours': profile.weeklyHours,
        'occupation_id': profile.occupationId,
        'skills': profile.skills.map((skill) => <String, dynamic>{
              'skill_id': skill.skillId,
              'name': skill.name,
              'self_level': skill.selfLevel,
              'evidence_level': skill.evidenceLevel,
            }).toList(),
      };
}
