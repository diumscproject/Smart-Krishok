import 'package:flutter_test/flutter_test.dart';
import 'package:smart_krishok_dealer/api/money.dart';

void main() {
  group('Money', () {
    test('parses the backend string format exactly', () {
      expect(Money.parse('1350.00').paisa, 135000);
      expect(Money.parse('260.50').paisa, 26050);
      expect(Money.parse('0.10').paisa, 10);
      expect(Money.parse('7').paisa, 700);
      expect(Money.parse('7.5').paisa, 750);
      expect(Money.parse('-20.00').paisa, -2000);
    });

    test('rejects anything that would lose or invent money', () {
      expect(() => Money.parse('1.005'), throwsFormatException);
      expect(() => Money.parse('abc'), throwsFormatException);
      expect(() => Money.parse(''), throwsFormatException);
      expect(() => Money.parse('1e3'), throwsFormatException);
      expect(Money.tryParse(null), isNull);
      expect(Money.tryParse('x'), isNull);
    });

    test('adds without floating point error', () {
      // 0.1 + 0.2 != 0.3 in double; here it must be exact.
      expect(Money.parse('0.10') + Money.parse('0.20'), Money.parse('0.30'));
      var total = Money.zero;
      for (var i = 0; i < 1000; i++) {
        total += Money.parse('0.01');
      }
      expect(total.toApiString(), '10.00');
      expect((Money.parse('260.50') * 3).toApiString(), '781.50');
    });

    test('formats for display and for the wire', () {
      expect(Money.parse('1350.00').format(), 'Tk 1,350.00');
      expect(Money.parse('1234567.89').format(), 'Tk 1,234,567.89');
      expect(Money.parse('999.5').format(), 'Tk 999.50');
      expect(Money.parse('-1000.00').format(), '-Tk 1,000.00');
      expect(Money.parse('5000.00').toApiString(), '5000.00');
      expect(Money.zero.toApiString(), '0.00');
    });
  });
}
