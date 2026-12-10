import 'dart:typed_data';

import 'package:image_picker/image_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../api/api_client.dart';
import '../api/models.dart';
import '../state/app_state.dart';
import '../ui/common.dart';
import 'catalogue_screen.dart';

/// Leaf doctor: photo → disease, confidence and remedy. The remedy links to approved products
/// under the farmer's scheme, in stock at an authorized dealer in his zone, so the farmer can
/// go straight to an order. This is what ties the AI to the transaction.
class DiagnoseScreen extends StatefulWidget {
  const DiagnoseScreen({super.key, this.picker});
  final ImagePicker? picker;

  @override
  State<DiagnoseScreen> createState() => _DiagnoseScreenState();
}

class _DiagnoseScreenState extends State<DiagnoseScreen> {
  Uint8List? _image;
  String _filename = 'leaf.jpg';
  bool _busy = false;
  Object? _error;
  Diagnosis? _result;

  Future<void> _pick(ImageSource source) async {
    try {
      final f = await (widget.picker ?? ImagePicker())
          .pickImage(source: source, maxWidth: 1280, maxHeight: 1280, imageQuality: 85);
      if (f == null) return;
      final bytes = await f.readAsBytes();
      setState(() {
        _image = bytes;
        _filename = f.name.isEmpty ? 'leaf.jpg' : f.name;
        _result = null;
        _error = null;
      });
      await _analyse();
    } catch (e) {
      setState(() => _error = e is ApiException ? e : ApiException(null, 'CAMERA', 'Could not open the camera: $e'));
    }
  }

  Future<void> _analyse() async {
    final img = _image;
    if (img == null) return;
    final app = AppScope.read(context);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final d = await app.api.diagnoseLeaf(img, filename: _filename, farmerId: app.farmer?.id);
      if (mounted) setState(() => _result = d);
    } catch (e) {
      if (mounted) setState(() => _error = e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Leaf doctor')),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Take a clear photo of one sick leaf on a plain background.', style: TextStyle(fontSize: 18)),
        const SizedBox(height: 12),
        Row(children: [
          Expanded(
            child: ElevatedButton.icon(
                onPressed: _busy ? null : () => _pick(ImageSource.camera),
                icon: const Icon(Icons.photo_camera),
                label: const Text('Camera')),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: OutlinedButton.icon(
                onPressed: _busy ? null : () => _pick(ImageSource.gallery),
                icon: const Icon(Icons.photo_library),
                label: const Text('Gallery')),
          ),
        ]),
        if (_image != null) ...[
          const SizedBox(height: 12),
          ClipRRect(
            borderRadius: BorderRadius.circular(8),
            child: Image.memory(_image!, height: 220, fit: BoxFit.cover),
          ),
        ],
        if (_busy)
          const Padding(
            padding: EdgeInsets.all(16),
            child: Row(children: [
              CircularProgressIndicator(),
              SizedBox(width: 16),
              Expanded(child: Text('Checking the leaf…', style: TextStyle(fontSize: 18))),
            ]),
          ),
        if (_error != null) ...[const SizedBox(height: 12), ErrorPanel(error: _error!, onRetry: _image == null ? null : _analyse)],
        if (_result != null) DiagnosisView(result: _result!),
      ]),
    );
  }
}

class DiagnosisView extends StatelessWidget {
  const DiagnosisView({super.key, required this.result});
  final Diagnosis result;

  @override
  Widget build(BuildContext context) {
    final r = result;
    final pct = (r.confidence * 100).round();
    final color = r.isHealthy ? krishokGreen : (r.lowConfidence ? warnOrange : rejectRed);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const SizedBox(height: 16),
      Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(r.displayName, key: const Key('diseaseName'),
                style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold, color: color)),
            if (r.crop.isNotEmpty) Text('Crop: ${r.crop}', style: const TextStyle(fontSize: 16)),
            const SizedBox(height: 8),
            Text('Confidence: $pct%', key: const Key('confidence'), style: const TextStyle(fontSize: 18)),
            const SizedBox(height: 4),
            LinearProgressIndicator(value: r.confidence.clamp(0, 1), minHeight: 10, color: color),
            if (r.message != null) ...[
              const SizedBox(height: 10),
              Text(r.message!, style: const TextStyle(fontSize: 17, color: warnOrange, fontWeight: FontWeight.w600)),
            ],
          ]),
        ),
      ),
      if (r.remedy.isNotEmpty || r.remedyBn != null)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(r.isHealthy ? 'Advice' : 'Remedy', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w600)),
              const SizedBox(height: 6),
              if (r.remedy.isNotEmpty) Text(r.remedy, style: const TextStyle(fontSize: 17)),
              if (r.remedyBn != null) ...[const SizedBox(height: 6), Text(r.remedyBn!, style: const TextStyle(fontSize: 17))],
              if (r.note != null) ...[const SizedBox(height: 6), Text(r.note!, style: const TextStyle(color: Colors.black54))],
            ]),
          ),
        ),
      if (r.products.isNotEmpty) ...[
        const SizedBox(height: 8),
        const Text('Approved products for this, near you', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w600)),
        const Text('Under your scheme, in stock at authorized dealers in your zone. Tap a dealer to order.',
            style: TextStyle(fontSize: 15, color: Colors.black54)),
        for (final p in r.products)
          Card(
            key: Key('remedyProduct-${p.productId}'),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('${p.name} · ${p.unitPrice.format()}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w600)),
                Text('${p.unit} · your season limit left: ${p.remainingLimit}'),
                if (p.dealers.isEmpty) const Text('No dealer in your zone has it in stock now.', style: TextStyle(color: warnOrange)),
                for (final d in p.dealers)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: const Icon(Icons.storefront, color: krishokGreen),
                    title: Text(d.shopName),
                    subtitle: Text('In stock: ${d.inStock}'),
                    trailing: const Icon(Icons.add_shopping_cart),
                    onTap: () => Navigator.of(context).push(MaterialPageRoute(
                      builder: (_) => CatalogueScreen(
                        dealerId: d.dealerId,
                        shopName: d.shopName,
                        initialCart: p.remainingLimit > 0 ? {p.productId: 1} : const {},
                      ),
                    )),
                  ),
              ]),
            ),
          ),
      ] else if (!r.isHealthy && !r.lowConfidence && r.backendError != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text('Could not load matching products: ${r.backendError}', style: const TextStyle(color: warnOrange)),
        ),
      const SizedBox(height: 8),
      const Text('The model was trained mostly on lab photos, so results in the field can be less accurate. '
          'Ask your agriculture officer if unsure.', style: TextStyle(fontSize: 14, color: Colors.black54)),
    ]);
  }
}
