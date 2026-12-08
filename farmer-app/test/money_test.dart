import 'package:farmer_app/api/money.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('Money', () {
    test('parses backend strings exactly into paisa', () {
      expect(Money.parse('1350.00').paisa, 135000);
      expect(Money.parse('0.10').paisa, 10);
      expect(Money.parse('260').paisa, 26000);
      expect(Money.parse('12.5').paisa, 1250);
      expect(Money.parse('-40.05').paisa, -4005);
    });

    test('round-trips to the wire format', () {
      for (final s in ['1350.00', '0.01', '999999.99', '0.00', '-5.10']) {
        expect(Money.parse(s).toApiString(), s);
      }
    });

    test('sums that break doubles stay exact', () {
      // 0.1 + 0.2 != 0.3 in floating point; it must here.
      expect((Money.parse('0.10') + Money.parse('0.20')).toApiString(), '0.30');
      var total = Money.zero;
      for (var i = 0; i < 1000; i++) {
        total += Money.parse('0.01');
      }
      expect(total.toApiString(), '10.00');
      expect(Money.parse('1350.00').times(3).toApiString(), '4050.00');
    });

    test('formats with taka sign and thousands separators', () {
      expect(Money.parse('1350.00').format(), '৳ 1,350.00');
      expect(Money.parse('1234567.80').format(), '৳ 1,234,567.80');
      expect(Money.parse('5').format(), '৳ 5.00');
    });

    test('rejects malformed input', () {
      for (final s in ['', 'abc', '1.234', '1,000.00', '.', '1e5']) {
        expect(() => Money.parse(s), throwsFormatException, reason: s);
      }
      expect(Money.tryParse(null), isNull);
      expect(Money.tryParse('x'), isNull);
    });

    test('compares', () {
      expect(Money.parse('10.00') > Money.parse('9.99'), isTrue);
      expect(Money.parse('10.00') == Money.parse('10'), isTrue);
    });
  });
}
