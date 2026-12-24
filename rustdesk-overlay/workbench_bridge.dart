import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';

import '../../common.dart';
import '../../models/input_model.dart';
import '../../models/model.dart';
import '../../models/platform_model.dart';

/// A USB-only, opt-in controller for an existing authenticated RustDesk session.
/// The app owns the connection; no independent login or host control is granted.
class WorkbenchBridge {
  WorkbenchBridge(this.ffi, this.peerId, this.isForeground);

  static const port = 8766;
  final FFI ffi;
  final String peerId;
  final bool Function() isForeground;
  HttpServer? _server;
  String? _token;
  bool _busy = false;
  String? get token => _token;
  bool get enabled => _server != null;

  bool get ready => isForeground() && !ffi.closed &&
      ffi.ffiModel.pi.isSet.value && !ffi.ffiModel.waitForFirstImage.value &&
      ffi.imageModel.image != null;

  Future<String> start() async {
    if (!ready) throw StateError('Remote desktop is not connected');
    if (enabled) return _token!;
    final random = Random.secure();
    final token = List.generate(24, (_) => random.nextInt(256))
        .map((value) => value.toRadixString(16).padLeft(2, '0')).join();
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, port);
    _server = server;
    _token = token;
    server.listen(_handle);
    return token;
  }

  Future<void> stop() async {
    final server = _server;
    _server = null;
    _token = null;
    await server?.close(force: true);
  }

  Future<void> _json(HttpResponse response, int status, Object value) async {
    response.statusCode = status;
    response.headers.contentType = ContentType.json;
    response.write(jsonEncode(value));
    await response.close();
  }

  Future<void> _handle(HttpRequest request) async {
    final response = request.response;
    if (_token == null || request.headers.value('authorization') != 'Bearer $_token') {
      await _json(response, 401, {'error': 'Bridge authorization required'});
      return;
    }
    if (!ready) {
      await _json(response, 409, {'error': 'Remote session is not ready'});
      return;
    }
    if (_busy) {
      await _json(response, 409, {'error': 'Another bridge operation is active'});
      return;
    }
    _busy = true;
    try {
      final image = ffi.imageModel.image!;
      final width = image.width;
      final height = image.height;
      final display = ffi.ffiModel.pi.currentDisplay;
      final rect = ffi.ffiModel.pi.getDisplayRect(display);
      if (rect == null) throw StateError('Select one remote monitor');
      if (request.method == 'GET' && request.uri.path == '/status') {
        await _json(response, 200, {
          'peer': peerId, 'ready': true,
          'width': width, 'height': height,
          'display': display,
          'input': ffi.ffiModel.keyboard && !ffi.ffiModel.viewOnly,
        });
      } else if (request.method == 'GET' && request.uri.path == '/frame') {
        final snapshot = image.clone();
        try {
          final png = await snapshot.toByteData(format: ui.ImageByteFormat.png);
          if (png == null) throw StateError('Frame conversion failed');
          response.headers.contentType = ContentType('image', 'png');
          response.headers.set('cache-control', 'no-store');
          response.add(png.buffer.asUint8List(png.offsetInBytes, png.lengthInBytes));
          await response.close();
        } finally {
          snapshot.dispose();
        }
      } else if (request.method == 'POST' && request.uri.path == '/action') {
        if (!ffi.ffiModel.keyboard || ffi.ffiModel.viewOnly ||
            !ffi.inputModel.keyboardInputAllowed) {
          await _json(response, 403, {'error': 'Peer input is not enabled'});
          return;
        }
        if (request.contentLength < 0 || request.contentLength > 8192) {
          await _json(response, 400, {'error': 'Invalid request length'});
          return;
        }
        final action = jsonDecode(await utf8.decoder.bind(request).join());
        if (action is! Map<String, dynamic> || action['peer'] != peerId ||
            !ready || !enabled || ffi.ffiModel.pi.currentDisplay != display ||
            ffi.imageModel.image?.width != action['width'] ||
            ffi.imageModel.image?.height != action['height'] ||
            action['display'] != display) {
          throw StateError('Remote session changed');
        }
        if (action['name'] == 'click') {
          final x = action['x'];
          final y = action['y'];
          if (x is! num || y is! num || x < 0 || y < 0 ||
              x >= width || y >= height) {
            throw ArgumentError('Click is outside the current frame');
          }
          await ffi.inputModel.moveMouse(
              rect.left + x * rect.width / width,
              rect.top + y * rect.height / height);
          await ffi.inputModel.tap(MouseButtons.left);
        } else if (action['name'] == 'type') {
          final text = action['text'];
          if (text is! String || text.length > 2000) {
            throw ArgumentError('Invalid text');
          }
          await bind.sessionInputString(sessionId: ffi.sessionId, value: text);
        } else if (action['name'] == 'scroll') {
          final delta = action['delta'];
          if (delta is! int || delta.abs() > 1000) throw ArgumentError('Invalid scroll');
          await ffi.inputModel.scroll(delta);
        } else {
          throw ArgumentError('Unsupported action');
        }
        await _json(response, 200, {'dispatched': true, 'peer': peerId});
      } else {
        await _json(response, 404, {'error': 'Unknown endpoint'});
      }
    } catch (error) {
      debugPrint('Workbench bridge: ${error.runtimeType}');
      try {
        await _json(response, 400, {'error': 'Bridge operation failed'});
      } catch (_) {
        // The client may disconnect while the response is being sent.
      }
    } finally {
      _busy = false;
    }
  }
}
