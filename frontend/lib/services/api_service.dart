import 'dart:async';
import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:flutter_dotenv/flutter_dotenv.dart';
import 'package:frontend/models/career_tree.dart';
import 'package:frontend/models/learning_advice.dart';
import 'package:frontend/models/occupation_option.dart';
import 'package:frontend/models/progress_review.dart';
import 'package:frontend/models/recommendation.dart';
import 'package:frontend/models/skill_log.dart';
import 'package:frontend/models/skill_option.dart';

class ApiException implements Exception {
  const ApiException(this.message, {this.statusCode});

  final String message;
  final int? statusCode;

  @override
  String toString() => message;
}

class ApiService {
  /// 可注入的 HTTP 客户端：生产用默认 Client，widget 测试换成 MockClient。
  /// 测试结束后要还原，避免影响同一进程里的其他用例。
  @visibleForTesting
  static http.Client client = http.Client();

  /// 单次 HTTP 请求的等待上限。后端卡死时界面要在 8 秒内落到错误态，
  /// 不能无限转圈；该值与 `live_e2e_scratch.dart` 的「接受连接但不响应」用例配套。
  /// 非 const 是为了让 widget 测试能临时调小，真实超时分支不必等满 8 秒。
  static Duration requestTimeout = const Duration(seconds: 8);

  static String get baseUrl {
    final configuredUrl = dotenv.env['BASE_URL']?.trim();
    if (configuredUrl == null || configuredUrl.isEmpty) {
      throw StateError('请在 .env 中配置 BASE_URL');
    }
    return configuredUrl.replaceFirst(RegExp(r'/+$'), '');
  }

  static Future<Map<String, dynamic>> _requestJson(
    Uri uri, {
    Map<String, dynamic>? body,
    Duration? timeout,
  }) async {
    final wait = timeout ?? requestTimeout;
    final http.Response response;
    try {
      final future = body == null
          ? client.get(uri, headers: const <String, String>{
              'Accept': 'application/json',
            })
          : client.post(uri, headers: const <String, String>{
              'Accept': 'application/json',
              'Content-Type': 'application/json',
            }, body: jsonEncode(body));
      response = await future.timeout(wait);
    } on TimeoutException {
      throw ApiException('连不上服务：$uri（${wait.inSeconds} 秒无响应，已放弃等待）');
    } on Exception catch (error) {
      throw ApiException('连不上服务：$uri（$error）');
    }

    final dynamic decoded = jsonDecode(response.body);
    if (decoded is! Map<String, dynamic>) {
      throw ApiException('响应不是 JSON 对象', statusCode: response.statusCode);
    }
    final code = decoded['code'];
    if (response.statusCode != 200 || code != 200) {
      final message = decoded['message'] is String
          ? decoded['message'] as String
          : '接口返回 code=$code, HTTP ${response.statusCode}';
      throw ApiException(message, statusCode: response.statusCode);
    }
    return decoded;
  }

  static Future<RecommendationResult> fetchRecommendations(
    Map<String, dynamic> profile,
  ) async {
    final decoded = await _requestJson(
      Uri.parse('$baseUrl/api/v1/recommendations'),
      body: <String, dynamic>{'profile': profile},
    );
    final rawData = decoded['data'];
    if (rawData is! Map<String, dynamic>) {
      throw ApiException('推荐数据格式错误');
    }
    return RecommendationResult.fromJson(rawData);
  }

  static Future<List<SkillOption>> fetchSkills() async {
    final decoded = await _requestJson(Uri.parse('$baseUrl/api/v1/skills'));
    final rawSkills = decoded['data'];
    if (rawSkills is! List) {
      throw ApiException('技能数据格式错误');
    }
    return rawSkills
        .whereType<Map<String, dynamic>>()
        .map(SkillOption.fromJson)
        .where((skill) => skill.usedInKb)
        .toList();
  }

  /// `GET /api/v1/tree/{occupation_id}`：该职业的三层发展树（api_spec §3.6）。
  ///
  /// 职业 ID 写错时后端返 404 + 统一信封，`_requestJson` 已把它转成
  /// [ApiException]（message 即「职业不存在：xxx」），不会退化成空树，
  /// 所以界面能区分「ID 错了」和「这个职业没要求」。
  static Future<CareerTree> fetchCareerTree(String occupationId) async {
    final decoded = await _requestJson(
      Uri.parse('$baseUrl/api/v1/tree/${Uri.encodeComponent(occupationId)}'),
    );
    final rawData = decoded['data'];
    if (rawData is! Map<String, dynamic>) {
      throw ApiException('发展树数据格式错误');
    }
    return CareerTree.fromJson(rawData);
  }

  static Future<List<OccupationOption>> fetchOccupations() async {
    final decoded = await _requestJson(Uri.parse('$baseUrl/api/v1/occupations'));
    final rawData = decoded['data'];
    if (rawData is! Map<String, dynamic> || rawData['items'] is! List) {
      throw ApiException('职业数据格式错误');
    }
    return (rawData['items'] as List<dynamic>)
        .whereType<Map<String, dynamic>>()
        .map(OccupationOption.fromJson)
        .toList();
  }

  /// 学习建议的等待上限：大模型生成比普通查询慢，8 秒不够；
  /// 后端自身对模型调用设了 20 秒超时并降级为规则建议，30 秒总能拿到结果。
  static const Duration adviceTimeout = Duration(seconds: 30);

  /// `POST /api/v1/learning-advice`：单技能的学习建议（api_spec §3.9）。
  ///
  /// 大模型调用是尽力而为：后端未配置密钥或调用失败时返回 `source=fallback`
  /// 的规则建议，仍算成功响应；HTTP 层失败（断网、5xx）才抛 [ApiException]。
  static Future<LearningAdvice> fetchLearningAdvice({
    required String occupationId,
    required String skillId,
    required int currentLevel,
    required int requiredLevel,
    String? evidenceLevel,
  }) async {
    final decoded = await _requestJson(
      Uri.parse('$baseUrl/api/v1/learning-advice'),
      body: <String, dynamic>{
        'occupation_id': occupationId,
        'skill_id': skillId,
        'current_level': currentLevel,
        'required_level': requiredLevel,
        if (evidenceLevel != null) 'evidence_level': evidenceLevel,
      },
      timeout: adviceTimeout,
    );
    final rawData = decoded['data'];
    if (rawData is! Map<String, dynamic>) {
      throw ApiException('学习建议数据格式错误');
    }
    return LearningAdvice.fromJson(rawData);
  }

  /// `POST /api/v1/progress-review`：每周学习进步回顾（api_spec §3.10）。
  ///
  /// 学习记录在本地长期保存，请求时只把本周记录带给后端做统计与生成；
  /// 与学习建议相同，未配置密钥或调用失败时返回 `source=fallback` 的规则总结。
  static Future<ProgressReview> fetchProgressReview({
    required String occupationId,
    required String skillId,
    required int currentLevel,
    required int requiredLevel,
    required String weekStart,
    required List<SkillLogEntry> entries,
  }) async {
    final decoded = await _requestJson(
      Uri.parse('$baseUrl/api/v1/progress-review'),
      body: <String, dynamic>{
        'occupation_id': occupationId,
        'skill_id': skillId,
        'current_level': currentLevel,
        'required_level': requiredLevel,
        'week_start': weekStart,
        'entries': entries.map((entry) {
          var note = entry.note ?? '';
          if (entry.links.isNotEmpty) {
            final linksText = '参考链接：${entry.links.join('，')}';
            note = note.isEmpty ? linksText : '$note\n$linksText';
          }
          if (note.length > 500) {
            note = note.substring(0, 500);
          }
          return <String, dynamic>{
            'date': entry.date,
            'minutes': entry.minutes,
            'activity': entry.activity,
            if (note.isNotEmpty) 'note': note,
          };
        }).toList(),
      },
      timeout: adviceTimeout,
    );
    final rawData = decoded['data'];
    if (rawData is! Map<String, dynamic>) {
      throw ApiException('周总结数据格式错误');
    }
    return ProgressReview.fromJson(rawData);
  }
}
