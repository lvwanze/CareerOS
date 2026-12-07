import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_dotenv/flutter_dotenv.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:frontend/career_profile.dart';
import 'package:frontend/recommendation_page.dart';
import 'package:frontend/services/api_service.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _profile = CareerProfile(
  name: '测试同学',
  targetRole: 'Web Developers',
  experience: '刚刚起步',
  skills: <ProfileSkill>[
    ProfileSkill(
      skillId: 'SKILL-ONET-2.B.3.e',
      name: '编程',
      selfLevel: 2,
      evidenceLevel: 'self',
    ),
  ],
  weeklyHours: 6,
  occupationId: 'OCC-ONET-15-1254.00',
);

Map<String, dynamic> _envelope(Map<String, dynamic> data) => <String, dynamic>{
      'code': 200,
      'message': 'success',
      'data': data,
      'request_id': 'req-test',
    };

Future<void> _pumpPage(WidgetTester tester) async {
  await tester.pumpWidget(
    const MaterialApp(home: RecommendationPage(profile: _profile)),
  );
  await tester.pumpAndSettle();
}

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    dotenv.testLoad(fileInput: 'BASE_URL=http://127.0.0.1:8000');
  });

  tearDown(() {
    ApiService.client = http.Client();
    ApiService.requestTimeout = const Duration(seconds: 8);
  });

  testWidgets('推荐结果为空时展示空态文案', (WidgetTester tester) async {
    ApiService.client = MockClient((http.Request request) async {
      expect(request.method, 'POST');
      expect(request.url.path, '/api/v1/recommendations');
      return http.Response(
        jsonEncode(_envelope(<String, dynamic>{
          'user_id': '测试同学',
          'model_version': 'matcher-v1',
          'recommendations': <dynamic>[],
          'development_paths': <dynamic>[],
        })),
        200,
        headers: <String, String>{
          'content-type': 'application/json; charset=utf-8',
        },
      );
    });

    await _pumpPage(tester);

    expect(find.text('暂无可推荐的职业，请补充技能画像后重试。'), findsOneWidget);
  });

  testWidgets('接口返回业务错误时展示错误原因与重试按钮', (WidgetTester tester) async {
    ApiService.client = MockClient((http.Request request) async {
      return http.Response(
        jsonEncode(<String, dynamic>{
          'code': 500,
          'message': '服务内部错误',
          'data': null,
          'request_id': 'req-test',
        }),
        500,
        headers: <String, String>{
          'content-type': 'application/json; charset=utf-8',
        },
      );
    });

    await _pumpPage(tester);

    expect(find.textContaining('无法获取推荐：服务内部错误'), findsOneWidget);
    expect(find.widgetWithText(OutlinedButton, '重试'), findsOneWidget);
  });

  testWidgets('请求超时后落到错误态，不无限转圈', (WidgetTester tester) async {
    ApiService.requestTimeout = const Duration(milliseconds: 200);
    final Completer<http.Response> neverResponds = Completer<http.Response>();
    ApiService.client = MockClient(
      (http.Request request) => neverResponds.future,
    );

    await tester.pumpWidget(
      const MaterialApp(home: RecommendationPage(profile: _profile)),
    );
    await tester.pump();
    expect(find.byType(CircularProgressIndicator), findsOneWidget);

    // 推进假时钟越过 200ms 超时线，异常由 ApiService 转成 ApiException。
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pumpAndSettle();

    expect(find.textContaining('已放弃等待'), findsOneWidget);
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(find.widgetWithText(OutlinedButton, '重试'), findsOneWidget);
  });
}
