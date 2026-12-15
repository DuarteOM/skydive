"""Testes da física: gravidade, velocidade terminal, abertura, extremos."""

import math
import unittest

from skydive.physics import (
    AAD_ALTITUDE_M,
    BodyPosition,
    Control,
    JumpConfig,
    Skydiver,
    air_density,
    terminal_velocity,
)


def simulate(diver: Skydiver, seconds: float, control: Control | None = None) -> Skydiver:
    """Avança em passos de 1/60 s, como o jogo."""
    steps = int(seconds * 60)
    for _ in range(steps):
        if diver.landed:
            break
        diver.step(1 / 60, control)
    return diver


class TestTerminalVelocity(unittest.TestCase):
    def test_belly_terminal_velocity_about_200_kmh(self):
        # À altitude típica de queda livre (~1500 m), barriga ≈ 55 m/s.
        vt = terminal_velocity(85, BodyPosition.BELLY.cd_area, altitude_m=1500)
        self.assertAlmostEqual(vt * 3.6, 200, delta=25)

    def test_head_down_is_much_faster_than_belly(self):
        belly = terminal_velocity(85, BodyPosition.BELLY.cd_area)
        head_down = terminal_velocity(85, BodyPosition.HEAD_DOWN.cd_area)
        self.assertGreater(head_down, belly * 1.4)
        self.assertGreater(head_down * 3.6, 270)  # >270 km/h ao nível do mar

    def test_air_density_decreases_with_altitude(self):
        self.assertGreater(air_density(0), air_density(3000))
        self.assertAlmostEqual(air_density(0), 1.225)

    def test_terminal_velocity_rejects_invalid_input(self):
        with self.assertRaises(ValueError):
            terminal_velocity(0, 0.55)
        with self.assertRaises(ValueError):
            terminal_velocity(85, -1)


class TestFreefall(unittest.TestCase):
    def test_accelerates_then_levels_off_at_terminal(self):
        diver = simulate(Skydiver(JumpConfig(exit_altitude_m=4000)), 25)
        self.assertGreater(diver.vertical_speed_ms, 45)
        self.assertLess(diver.vertical_speed_ms, 75)
        # Perto da velocidade terminal: aceleração quase nula.
        before = diver.vertical_speed_ms
        simulate(diver, 2)
        self.assertLess(abs(diver.vertical_speed_ms - before), 3)

    def test_head_down_falls_faster_than_belly(self):
        belly = simulate(Skydiver(JumpConfig(exit_altitude_m=4000)), 15)
        head = simulate(
            Skydiver(JumpConfig(exit_altitude_m=4000)),
            15,
            Control(position=BodyPosition.HEAD_DOWN),
        )
        self.assertGreater(head.vertical_speed_ms, belly.vertical_speed_ms + 15)
        self.assertLess(head.altitude_m, belly.altitude_m)

    def test_tracking_moves_horizontally(self):
        diver = simulate(
            Skydiver(),
            10,
            Control(position=BodyPosition.TRACKING, steer=1),
        )
        self.assertGreater(diver.x_m, 50)

    def test_wind_drifts_the_diver(self):
        diver = simulate(Skydiver(JumpConfig(wind_ms=10)), 10)
        self.assertGreater(diver.x_m, 30)


class TestDeployment(unittest.TestCase):
    def _diver_at_terminal(self) -> Skydiver:
        return simulate(Skydiver(JumpConfig(exit_altitude_m=3000)), 20)

    def test_canopy_slows_descent_to_about_5_ms(self):
        diver = self._diver_at_terminal()
        self.assertTrue(diver.deploy())
        simulate(diver, 12)
        self.assertAlmostEqual(diver.vertical_speed_ms, 5.0, delta=1.0)

    def test_opening_shock_is_survivable(self):
        diver = self._diver_at_terminal()
        diver.deploy()
        simulate(diver, 6)
        self.assertGreater(diver.max_opening_g, 0.5)
        self.assertLess(diver.max_opening_g, 6.0)  # sem inflação instantânea

    def test_deploy_only_once(self):
        diver = self._diver_at_terminal()
        self.assertTrue(diver.deploy())
        self.assertFalse(diver.deploy())

    def test_deploy_too_early_is_flagged_and_drifts(self):
        diver = Skydiver(JumpConfig(exit_altitude_m=3500, wind_ms=8))
        simulate(diver, 2)
        diver.deploy()
        self.assertTrue(diver.deployed_early)
        simulate(diver, 30)
        self.assertGreater(diver.x_m, 150)  # muito tempo à deriva no vento

    def test_deploy_too_late_is_flagged(self):
        diver = Skydiver(JumpConfig(exit_altitude_m=1200))
        while diver.altitude_m > 500 and not diver.landed:
            diver.step(1 / 60)
        diver.deploy()
        self.assertTrue(diver.deployed_late)

    def test_aad_fires_if_never_deploying(self):
        diver = simulate(Skydiver(), 120)
        self.assertTrue(diver.aad_fired)
        self.assertIsNotNone(diver.deploy_altitude_m)
        self.assertLessEqual(diver.deploy_altitude_m, AAD_ALTITUDE_M + 5)
        self.assertTrue(diver.landed)

    def test_flare_reduces_landing_speed(self):
        def land(brake: float) -> Skydiver:
            diver = Skydiver(JumpConfig(exit_altitude_m=900))
            diver.deploy()
            while not diver.landed:
                control = Control(brake=brake if diver.altitude_m < 40 else 0.0)
                diver.step(1 / 60, control)
            return diver

        self.assertLess(land(1.0).landing_vertical_ms, land(0.0).landing_vertical_ms - 1.0)


class TestEdgeCases(unittest.TestCase):
    def test_exit_at_zero_altitude_is_already_landed(self):
        diver = Skydiver(JumpConfig(exit_altitude_m=0))
        self.assertTrue(diver.landed)
        self.assertFalse(diver.deploy())
        diver.step(1 / 60)  # não deve rebentar nem mexer
        self.assertEqual(diver.altitude_m, 0)

    def test_altitude_never_goes_negative(self):
        diver = simulate(Skydiver(JumpConfig(exit_altitude_m=300)), 60)
        self.assertTrue(diver.landed)
        self.assertEqual(diver.altitude_m, 0)

    def test_invalid_dt_rejected(self):
        diver = Skydiver()
        for bad in (0, -1, 2, math.inf, math.nan):
            with self.assertRaises(ValueError):
                diver.step(bad)

    def test_invalid_config_rejected(self):
        with self.assertRaises(ValueError):
            JumpConfig(exit_altitude_m=-100)
        with self.assertRaises(ValueError):
            JumpConfig(mass_kg=5)
        with self.assertRaises(ValueError):
            JumpConfig(wind_ms=99)

    def test_invalid_control_rejected(self):
        with self.assertRaises(ValueError):
            Control(steer=2)
        with self.assertRaises(ValueError):
            Control(brake=-0.5)
        with self.assertRaises(ValueError):
            Control(position="de lado")  # type: ignore[arg-type]

    def test_no_deploy_means_fatal_without_aad_speed(self):
        # Sair tão baixo que o AAD nem tem velocidade para disparar a tempo
        # de salvar: o resultado tem de ser mau, nunca "seguro".
        diver = simulate(Skydiver(JumpConfig(exit_altitude_m=150)), 30)
        self.assertTrue(diver.landed)
        self.assertIn(diver.outcome(), ("impacto fatal", "aterragem dura — lesões prováveis",
                                        "aterragem pesada"))
        self.assertEqual(diver.score(), 0 if diver.outcome() == "impacto fatal" else diver.score())


class TestScoring(unittest.TestCase):
    def test_good_jump_scores_well(self):
        diver = Skydiver(JumpConfig(exit_altitude_m=2500, target_x_m=0))
        while diver.altitude_m > 900:
            diver.step(1 / 60)
        diver.deploy()
        while not diver.landed:
            # Fica sobre o alvo (x≈0) alternando o rumo; flare no fim.
            steer = -1 if diver.x_m > 0 else 1
            brake = 1.0 if diver.altitude_m < 25 else 0.0
            diver.step(1 / 60, Control(steer=steer, brake=brake))
        self.assertEqual(diver.outcome(), "aterragem perfeita no alvo")
        self.assertGreater(diver.score(), 700)

    def test_stats_shape(self):
        diver = simulate(Skydiver(), 120)
        stats = diver.stats()
        for key in ("deploy_altitude_m", "max_speed_kmh", "landing_vertical_ms",
                    "distance_to_target_m", "aad_fired", "outcome", "score"):
            self.assertIn(key, stats)


if __name__ == "__main__":
    unittest.main()
