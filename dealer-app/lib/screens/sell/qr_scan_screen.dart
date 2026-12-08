import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

/// Scans the QR code or barcode on the farmer's card and returns its text
/// (card number, phone or NID), which then goes to the normal lookup.
class QrScanScreen extends StatefulWidget {
  const QrScanScreen({super.key});

  @override
  State<QrScanScreen> createState() => _QrScanScreenState();
}

class _QrScanScreenState extends State<QrScanScreen> {
  final _controller = MobileScannerController(detectionSpeed: DetectionSpeed.noDuplicates);
  bool _done = false;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _onDetect(BarcodeCapture capture) {
    if (_done) return;
    for (final b in capture.barcodes) {
      final v = b.rawValue?.trim();
      if (v != null && v.isNotEmpty) {
        _done = true;
        Navigator.of(context).pop(_extract(v));
        return;
      }
    }
  }

  /// Cards may carry plain text or a small key=value payload such as
  /// `SK:card=880100000002`. Take the value, the lookup accepts any of them.
  static String _extract(String raw) {
    final m = RegExp(r'(?:card|phone|nid)\s*[=:]\s*([0-9A-Za-z-]+)').firstMatch(raw);
    return m?.group(1) ?? raw;
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Scan farmer card')),
      body: Stack(children: [
        MobileScanner(
          controller: _controller,
          onDetect: _onDetect,
          errorBuilder: (context, error) => Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Text(
                'Camera not available (${error.errorCode.name}). Go back and type the number instead.',
                textAlign: TextAlign.center,
                style: const TextStyle(fontSize: 18),
              ),
            ),
          ),
        ),
        const Positioned(
          left: 0,
          right: 0,
          bottom: 32,
          child: Text('Point the camera at the code on the card',
              textAlign: TextAlign.center,
              style: TextStyle(color: Colors.white, fontSize: 18, shadows: [Shadow(blurRadius: 4)])),
        ),
      ]),
    );
  }
}
