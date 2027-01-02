export interface paths {
    "/api/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Health */
        get: operations["get_health"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/ready": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Ready
         * @description Whether the API can calculate: its worker processes have started and answered.
         *
         *     `/api/health` says the server answers; this says it can also take calculations, so that a proxy
         *     or an orchestrator sends traffic only once it can.
         */
        get: operations["get_ready"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/models": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Models */
        get: operations["get_models"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/dpb/migrate": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Migrate Dpb */
        post: operations["migrate_dpb"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/fermi-energy/convert": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Convert Level */
        post: operations["convert_level"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/calc": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Calc */
        post: operations["post_calc"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/calc/batch": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Calc Batch */
        post: operations["post_calc_batch"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/doping-sweep": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Doping Sweep */
        post: operations["post_doping_sweep"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/band-diagram": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Band Diagram */
        post: operations["post_band_diagram"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/parse": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Parse */
        post: operations["post_parse"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/guess": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Guess */
        post: operations["post_guess"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/start": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Start */
        post: operations["post_start"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/fit": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Fit */
        post: operations["post_fit"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/demo": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Demo */
        get: operations["get_demo"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/feedback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Feedback */
        post: operations["post_feedback"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /**
         * AcceptedAssumptions
         * @description The assumptions a fit ran on, as its request accepted them, in core units.
         *
         *     `bounds` holds those of every parameter the fit found, and `band_1_degeneracy` and
         *     `band_2_degeneracy`, N1 and N2, are left out for a mode without valley multiplicities.
         *     `band_offset_slope_ev_per_k` is left out for a model other than DPB.
         *     For `fit-engine-v1`, `error_model` is `relative` or `absolute`, and `errors` holds ε or the
         *     SI error of each fitted quantity, defaults included; `error_scales` repeats an absolute one.
         *     `budget_s`, `starts` and `seed` are those the fit ran with. They record what the result rests
         *     on. Neither they nor a converged fit show that the model describes the sample. Results of the
         *     retired `joint-least-squares-v1` carry its absolute `error_scales` only.
         */
        AcceptedAssumptions: {
            /** Bounds */
            bounds: {
                [key: string]: components["schemas"]["BoundsResponse"];
            };
            /** Band 1 Degeneracy */
            band_1_degeneracy?: number | null;
            /** Band 2 Degeneracy */
            band_2_degeneracy?: number | null;
            /** Band Offset Slope Ev Per K */
            band_offset_slope_ev_per_k?: number | null;
            /** Error Scales */
            error_scales?: {
                [key: string]: number;
            } | null;
            /** Error Model */
            error_model?: ("relative" | "absolute") | null;
            /** Errors */
            errors?: {
                [key: string]: number;
            } | null;
            /** Budget S */
            budget_s?: number | null;
            /** Starts */
            starts?: number | null;
            /** Seed */
            seed?: number | null;
        };
        /**
         * BandDiagramRequest
         * @description What to draw. `parameters` holds every parameter of the mode in core units, as in a curve.
         * @example {
         *       "fit_mode": "spb_s",
         *       "model": "spb",
         *       "parameters": {
         *         "band_mass": 1.01,
         *         "mu_300_k": 100
         *       }
         *     }
         */
        BandDiagramRequest: {
            /** Model */
            model: string;
            /**
             * Parameterization
             * @default legacy_fermi
             * @enum {string}
             */
            parameterization?: "legacy_fermi" | "explicit_density_v1" | "explicit_fermi_v1" | "explicit_potential_v1" | "band_composition_v1";
            /** Band Configuration */
            band_configuration?: ("vb_vb" | "vb_cb" | "cb_cb") | null;
            /** Net Electron Density Per M3 */
            net_electron_density_per_m3?: number | null;
            /** Carrier Type */
            carrier_type?: ("p" | "n") | null;
            /**
             * Band Offset Slope Ev Per K
             * @default 0
             */
            band_offset_slope_ev_per_k?: number;
            /** Bands */
            bands?: components["schemas"]["BandInput"][] | null;
            /** Fit Mode */
            fit_mode: string;
            /** Parameters */
            parameters: {
                [key: string]: number;
            };
            /**
             * Band 1 Degeneracy
             * @default 1
             */
            band_1_degeneracy?: number;
            /**
             * Band 2 Degeneracy
             * @default 1
             */
            band_2_degeneracy?: number;
        };
        /**
         * BandDiagramResponse
         * @description Curves over `wavevector_nm_inv` (nm⁻¹), with energies divided by k_B (K).
         *
         *     Null marks a non-finite energy. `reference_mass_assumed` marks diagrams of modes without
         *     Hall data, SPB or DPB, whose curvature scale assumes a band-1 mass magnitude of one electron
         *     mass, as no data in them set it. `energy_window_k` is the energy span (K) to draw: the band
         *     edges and Fermi levels with their spread, at least 0.1 eV, above and below; the margin stops
         *     at −5 and 10 eV, but every level stays inside. Curves run past it, to be cut by the chart. The
         *     wavevector extent is set so that a band of 1 mₑ (or of 4 × the lightest band's mass, if that is
         *     less; a Kane band in a model with one) rises by that margin at its end.
         * @example {
         *       "curves": {
         *         "band_1_energy_k": [
         *           1751.01016,
         *           0,
         *           1751.01016
         *         ],
         *         "mu_300_k": [
         *           100,
         *           100,
         *           100
         *         ]
         *       },
         *       "energy_window_k": [
         *         -1160.45,
         *         1260.45
         *       ],
         *       "known_issues": [],
         *       "reference_mass_assumed": false,
         *       "wavevector_nm_inv": [
         *         -2,
         *         0,
         *         2
         *       ]
         *     }
         */
        BandDiagramResponse: {
            /** Wavevector Nm Inv */
            wavevector_nm_inv: number[];
            /** Curves */
            curves: {
                [key: string]: (number | null)[];
            };
            /** Known Issues */
            known_issues: string[];
            /** Reference Mass Assumed */
            reference_mass_assumed: boolean;
            /** Energy Window K */
            energy_window_k: [
                number,
                number
            ];
        };
        /**
         * BandInput
         * @description One band of a composition: its type, `vb` or `cb`, its valley count without spin, and its
         *     shape. Only the Kane and parabolic model (`kpb`) takes a `kane` band, exactly one.
         */
        BandInput: {
            /**
             * Type
             * @enum {string}
             */
            type: "vb" | "cb";
            /** Valleys */
            valleys: number;
            /**
             * Shape
             * @default parabolic
             * @enum {string}
             */
            shape?: "parabolic" | "kane";
        };
        /** BoundsInput */
        BoundsInput: {
            /** Lower */
            lower: number;
            /** Upper */
            upper: number;
        };
        /** BoundsResponse */
        BoundsResponse: {
            /** Lower */
            lower: number;
            /** Upper */
            upper: number;
        };
        /**
         * CalcBatchErrorItem
         * @description A kind with no curves: the status and body that `POST /api/calc` would answer for it.
         *
         *     422 for a kind refused or whose calculation has no result, 500 `internal_error` for a bug, and
         *     504 `calculation_timeout` for a kind that the batch had no time left to start.
         */
        CalcBatchErrorItem: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "measured" | "seebeck" | "seebeck_by_band" | "chemical_potential" | "electrical_conductivity" | "electrical_conductivity_by_band" | "thermal_conductivity" | "carrier_concentration_by_band" | "lorenz_number" | "power_factor" | "hall_mobility" | "weighted_mobility";
            /**
             * Status
             * @enum {integer}
             */
            status: 422 | 500 | 504;
            error: components["schemas"]["ErrorResponse"];
        };
        /**
         * CalcBatchRequest
         * @description Several kinds of curve for the same inputs, in one calculation: as many `POST /api/calc`
         *     requests that differ only in `kind`.
         *
         *     Each kind is asked for once. The batch takes one of the client's calculations, and its kinds
         *     share the solve of the chemical potential, as the parts of one curve do. `measurements` give an
         *     RMSE to the `measured` kind, and any other kind is refused with them, as `POST /api/calc` would.
         * @example {
         *       "band_1_degeneracy": 1,
         *       "band_2_degeneracy": 1,
         *       "band_configuration": "vb_cb",
         *       "fit_mode": "dpb_s_rho",
         *       "kinds": [
         *         "measured",
         *         "power_factor"
         *       ],
         *       "max_temperature_k": 500,
         *       "measurements": {
         *         "seebeck": {
         *           "temperature_k": [
         *             100,
         *             300,
         *             500
         *           ],
         *           "values": [
         *             0.0002,
         *             0.00009,
         *             0.00002
         *           ]
         *         }
         *       },
         *       "min_temperature_k": 100,
         *       "model": "dpb",
         *       "parameterization": "explicit_potential_v1",
         *       "parameters": {
         *         "A": 40000,
         *         "B": 1,
         *         "F": 1000,
         *         "G": 1,
         *         "band_offset_k": 1000,
         *         "m1": 1,
         *         "mass_ratio": 1.01,
         *         "mu_300_k": 372.6
         *       },
         *       "points": 5,
         *       "scattering": "acPh"
         *     }
         */
        CalcBatchRequest: {
            /** Model */
            model: string;
            /**
             * Parameterization
             * @default legacy_fermi
             * @enum {string}
             */
            parameterization?: "legacy_fermi" | "explicit_density_v1" | "explicit_fermi_v1" | "explicit_potential_v1" | "band_composition_v1";
            /** Band Configuration */
            band_configuration?: ("vb_vb" | "vb_cb" | "cb_cb") | null;
            /** Net Electron Density Per M3 */
            net_electron_density_per_m3?: number | null;
            /** Carrier Type */
            carrier_type?: ("p" | "n") | null;
            /**
             * Band Offset Slope Ev Per K
             * @default 0
             */
            band_offset_slope_ev_per_k?: number;
            /** Bands */
            bands?: components["schemas"]["BandInput"][] | null;
            /** Fit Mode */
            fit_mode: string;
            /** Scattering */
            scattering?: string | null;
            /** Parameters */
            parameters: {
                [key: string]: number;
            };
            /** Min Temperature K */
            min_temperature_k: number;
            /** Max Temperature K */
            max_temperature_k: number;
            /** Points */
            points?: number | null;
            /**
             * Band 1 Degeneracy
             * @default 1
             */
            band_1_degeneracy?: number;
            /**
             * Band 2 Degeneracy
             * @default 1
             */
            band_2_degeneracy?: number;
            /**
             * Extrapolated
             * @default false
             */
            extrapolated?: boolean;
            /** Measurements */
            measurements?: {
                [key: string]: components["schemas"]["MeasurementInput"];
            };
            /**
             * Rmse Points
             * @default 50
             */
            rmse_points?: number;
            /** Kinds */
            kinds: ("measured" | "seebeck" | "seebeck_by_band" | "chemical_potential" | "electrical_conductivity" | "electrical_conductivity_by_band" | "thermal_conductivity" | "carrier_concentration_by_band" | "lorenz_number" | "power_factor" | "hall_mobility" | "weighted_mobility")[];
        };
        /**
         * CalcBatchResponse
         * @description An answer for each kind, in the order asked for.
         * @example {
         *       "results": [
         *         {
         *           "kind": "measured",
         *           "result": {
         *             "core_version": "0.5.0",
         *             "curves": {
         *               "resistivity_ohm_m": [
         *                 0.000037045,
         *                 0.000084962,
         *                 0.000067745,
         *                 0.000049145,
         *                 0.000039899
         *               ],
         *               "seebeck_v_per_k": [
         *                 0.0002067,
         *                 0.00022794,
         *                 0.000088044,
         *                 0.000037177,
         *                 0.000020525
         *               ]
         *             },
         *             "known_issues": [],
         *             "measured_points": {
         *               "electrical_conductivity_s_per_m": {
         *                 "temperature_k": [
         *                   150,
         *                   300
         *                 ],
         *                 "values": [
         *                   100000,
         *                   25000
         *                 ]
         *               }
         *             },
         *             "rmse": {
         *               "seebeck": {
         *                 "unit": "%",
         *                 "value": 2.757
         *               }
         *             },
         *             "temperature_k": [
         *               100,
         *               200,
         *               300,
         *               400,
         *               500
         *             ]
         *           },
         *           "status": 200
         *         },
         *         {
         *           "error": {
         *             "code": "invalid_calculation",
         *             "details": [
         *               {
         *                 "code": "measurements_need_measured_kind",
         *                 "location": [
         *                   "body",
         *                   "kinds",
         *                   1
         *                 ],
         *                 "message": "RMSE compares the measured curves"
         *               }
         *             ],
         *             "message": "Invalid calculation"
         *           },
         *           "kind": "power_factor",
         *           "status": 422
         *         }
         *       ]
         *     }
         */
        CalcBatchResponse: {
            /** Results */
            results: (components["schemas"]["CalcBatchResultItem"] | components["schemas"]["CalcBatchErrorItem"])[];
        };
        /**
         * CalcBatchResultItem
         * @description A kind with curves: what `POST /api/calc` answers for it with 200, in `result`.
         */
        CalcBatchResultItem: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "measured" | "seebeck" | "seebeck_by_band" | "chemical_potential" | "electrical_conductivity" | "electrical_conductivity_by_band" | "thermal_conductivity" | "carrier_concentration_by_band" | "lorenz_number" | "power_factor" | "hall_mobility" | "weighted_mobility";
            /**
             * Status
             * @constant
             */
            status: 200;
            result: components["schemas"]["CalcResponse"];
        };
        /**
         * CalcRequest
         * @description What to calculate.
         *
         *     `parameters` holds every parameter of the mode in core units, including those of other
         *     scattering types. C and D are required only for mixed transport.
         *     Values outside a control's range are allowed, as a fit can end there. `points`
         *     defaults to the model's. `measurements` gives an RMSE for each quantity, and should hold only
         *     points in the fit range. `extrapolated` says that interpolation made up some of these points.
         *
         *     `kind` chooses the curves, and `GET /api/models` lists which a mode offers. `measurements` need
         *     the `measured` kind, because the known issues of a response are those of its curves, and an RMSE
         *     of other curves would not carry its own.
         * @example {
         *       "band_1_degeneracy": 1,
         *       "band_2_degeneracy": 1,
         *       "band_configuration": "vb_cb",
         *       "fit_mode": "dpb_s_rho",
         *       "max_temperature_k": 500,
         *       "measurements": {
         *         "seebeck": {
         *           "temperature_k": [
         *             100,
         *             300,
         *             500
         *           ],
         *           "values": [
         *             0.0002,
         *             0.00009,
         *             0.00002
         *           ]
         *         }
         *       },
         *       "min_temperature_k": 100,
         *       "model": "dpb",
         *       "parameterization": "explicit_potential_v1",
         *       "parameters": {
         *         "A": 40000,
         *         "B": 1,
         *         "F": 1000,
         *         "G": 1,
         *         "band_offset_k": 1000,
         *         "m1": 1,
         *         "mass_ratio": 1.01,
         *         "mu_300_k": 372.6
         *       },
         *       "points": 5,
         *       "scattering": "acPh"
         *     }
         */
        CalcRequest: {
            /** Model */
            model: string;
            /**
             * Parameterization
             * @default legacy_fermi
             * @enum {string}
             */
            parameterization?: "legacy_fermi" | "explicit_density_v1" | "explicit_fermi_v1" | "explicit_potential_v1" | "band_composition_v1";
            /** Band Configuration */
            band_configuration?: ("vb_vb" | "vb_cb" | "cb_cb") | null;
            /** Net Electron Density Per M3 */
            net_electron_density_per_m3?: number | null;
            /** Carrier Type */
            carrier_type?: ("p" | "n") | null;
            /**
             * Band Offset Slope Ev Per K
             * @default 0
             */
            band_offset_slope_ev_per_k?: number;
            /** Bands */
            bands?: components["schemas"]["BandInput"][] | null;
            /** Fit Mode */
            fit_mode: string;
            /** Scattering */
            scattering?: string | null;
            /** Parameters */
            parameters: {
                [key: string]: number;
            };
            /** Min Temperature K */
            min_temperature_k: number;
            /** Max Temperature K */
            max_temperature_k: number;
            /** Points */
            points?: number | null;
            /**
             * Band 1 Degeneracy
             * @default 1
             */
            band_1_degeneracy?: number;
            /**
             * Band 2 Degeneracy
             * @default 1
             */
            band_2_degeneracy?: number;
            /**
             * Extrapolated
             * @default false
             */
            extrapolated?: boolean;
            /** Measurements */
            measurements?: {
                [key: string]: components["schemas"]["MeasurementInput"];
            };
            /**
             * Rmse Points
             * @default 50
             */
            rmse_points?: number;
            /**
             * Kind
             * @default measured
             * @enum {string}
             */
            kind?: "measured" | "seebeck" | "seebeck_by_band" | "chemical_potential" | "electrical_conductivity" | "electrical_conductivity_by_band" | "thermal_conductivity" | "carrier_concentration_by_band" | "lorenz_number" | "power_factor" | "hall_mobility" | "weighted_mobility";
        };
        /**
         * CalcResponse
         * @description Curves by name, where each name ends in its unit, and null marks a value that is not finite.
         *
         *     `known_issues` names known errors that apply to this result, as in `GET /api/models`. `rmse` is
         *     empty without measurements. `measured_points` holds points made from the measurements sent,
         *     by name with its unit, at the rho temperatures: `electrical_conductivity_s_per_m` is 1/rho, with
         *     null for a rho of 0 or below; with R_H, `hall_mobility_cm2_per_v_s` is |R_H|/rho; with S,
         *     `power_factor_w_per_m_k2` is S²/rho and `weighted_mobility_snyder_cm2_per_v_s` is Snyder et
         *     al. 2020, eq 1. S and R_H measured at other temperatures are interpolated linearly onto the rho
         *     temperatures inside their own range, and null outside it. They use no model, so they go with
         *     the data the request sent, interpolated or not.
         * @example {
         *       "core_version": "0.5.0",
         *       "curves": {
         *         "resistivity_ohm_m": [
         *           0.000037045,
         *           0.000084962,
         *           0.000067745,
         *           0.000049145,
         *           0.000039899
         *         ],
         *         "seebeck_v_per_k": [
         *           0.0002067,
         *           0.00022794,
         *           0.000088044,
         *           0.000037177,
         *           0.000020525
         *         ]
         *       },
         *       "known_issues": [],
         *       "measured_points": {
         *         "electrical_conductivity_s_per_m": {
         *           "temperature_k": [
         *             150,
         *             300
         *           ],
         *           "values": [
         *             100000,
         *             25000
         *           ]
         *         }
         *       },
         *       "rmse": {
         *         "seebeck": {
         *           "unit": "%",
         *           "value": 2.757
         *         }
         *       },
         *       "temperature_k": [
         *         100,
         *         200,
         *         300,
         *         400,
         *         500
         *       ]
         *     }
         */
        CalcResponse: {
            /** Temperature K */
            temperature_k: number[];
            /**
             * Core Version
             * @description Core software version for provenance, not certification.
             * @default 0.5.0
             */
            core_version?: string;
            /** Curves */
            curves: {
                [key: string]: (number | null)[];
            };
            /** Known Issues */
            known_issues: string[];
            /** Issues */
            issues?: components["schemas"]["CalculationIssueResponse"][];
            /** Rmse */
            rmse: {
                [key: string]: components["schemas"]["RmseResponse"];
            };
            /** Measured Points */
            measured_points?: {
                [key: string]: components["schemas"]["MeasuredPointsResponse"];
            };
        };
        /**
         * CalculationIssueResponse
         * @description A numerical failure isolated to one curve or one observable's RMSE.
         */
        CalculationIssueResponse: {
            /**
             * Scope
             * @enum {string}
             */
            scope: "curve" | "rmse";
            /** Quantity */
            quantity: string;
            /** Temperature K */
            temperature_k: number[];
            /** Code */
            code: string;
        };
        /**
         * ColumnRead
         * @description A column as the parser read it. `unit_source` says where its unit came from: `chosen` by the
         *     request, named by the column's `header`, or SI by `default`, as nothing named one. It is left
         *     out where `unit` is, as with errors.
         */
        ColumnRead: {
            /** Column */
            column: number;
            /**
             * Role
             * @enum {string}
             */
            role: "temperature" | "seebeck" | "resistivity" | "conductivity" | "hall";
            /** Unit */
            unit?: ("K" | "C" | "V/K" | "uV/K" | "mV/K" | "Ohm*m" | "Ohm*cm" | "mOhm*cm" | "uOhm*m" | "uOhm*cm" | "S/m" | "S/cm" | "m^3/C" | "cm^3/C") | null;
            /** Unit Source */
            unit_source?: ("chosen" | "header" | "default") | null;
        };
        /**
         * ColumnRole
         * @description What a column holds, and the unit its values are written in. Columns count from 0.
         *
         *     In a request, `unit` is a user's choice, and without it the column's header unit, or SI,
         *     applies. In an answer it is the unit the column was read in. `input-data.md` of the core lists
         *     the units of each quantity.
         */
        ColumnRole: {
            /** Column */
            column: number;
            /**
             * Role
             * @enum {string}
             */
            role: "temperature" | "seebeck" | "resistivity" | "conductivity" | "hall";
            /** Unit */
            unit?: ("K" | "C" | "V/K" | "uV/K" | "mV/K" | "Ohm*m" | "Ohm*cm" | "mOhm*cm" | "uOhm*m" | "uOhm*cm" | "S/m" | "S/cm" | "m^3/C" | "cm^3/C") | null;
        };
        /**
         * ConvertedDpbPoint
         * @example {
         *       "band_configuration": "vb_cb",
         *       "mu_300_k": 152.23066229502982,
         *       "net_electron_density_per_m3": 0,
         *       "parameterization": "explicit_density_v1",
         *       "parameters": {
         *         "band_offset_k": 600,
         *         "m1": 1.2,
         *         "mass_ratio": 1.8
         *       }
         *     }
         */
        ConvertedDpbPoint: {
            /**
             * Parameterization
             * @default explicit_density_v1
             * @constant
             */
            parameterization?: "explicit_density_v1";
            /**
             * Band Configuration
             * @enum {string}
             */
            band_configuration: "vb_vb" | "vb_cb" | "cb_cb";
            /** Net Electron Density Per M3 */
            net_electron_density_per_m3: number;
            /** Parameters */
            parameters: {
                [key: string]: number;
            };
            /**
             * Mu 300 K
             * @description The chemical potential at 300 K of the same bands and density, in K from band 1's edge: the filling of `explicit_potential_v1`.
             */
            mu_300_k: number;
        };
        /**
         * ConvertedFermiEnergy
         * @description The filling `mu_300_k` that gives the same bands the same carriers, and so the same curves.
         *
         *     `bounds` and `mu_300_k_per_fermi_energy` come only where μ(300 K) depends on E_F alone: for SPB,
         *     and for SKB with `kane_gap_ev` in `held`. They hold for the sign of the mass in the point
         *     only: convert again if it changes. The factor is of first order in the error.
         * @example {
         *       "bounds": {
         *         "lower": -564.46,
         *         "upper": 914.58
         *       },
         *       "mu_300_k": 195.95,
         *       "mu_300_k_per_fermi_energy": 1.528
         *     }
         */
        ConvertedFermiEnergy: {
            /**
             * Mu 300 K
             * @description The chemical potential at 300 K, in K from the edge of the band, or of band 1. Keep every digit: with E_F in a gap (n = p) a rounded value is a real doping, which can change the sign of S at low temperature.
             */
            mu_300_k: number;
            /**
             * Mu 300 K Per Fermi Energy
             * @description The standard error of `mu_300_k` over that of E_F, dimensionless.
             */
            mu_300_k_per_fermi_energy?: number | null;
            /** @description The bounds of `mu_300_k` that allow the band the same fillings. A bound of E_F that leaves the band empty becomes the end of the default range, 2 eV. Left out also where every E_F in the bounds sent leaves it empty, or one is too large to convert. */
            bounds?: components["schemas"]["BoundsResponse"] | null;
        };
        /**
         * CurveAvailabilityResponse
         * @description Whether a mode offers a kind of curve for `POST /api/calc`.
         *
         *     `reason` is a code for one it does not offer, and a client shows `curve_unavailable.<reason>`
         *     through i18n. `relative` means that the size of the curve rests on an assumed value, not on
         *     data: carrier concentrations with no Hall data use m1 = 1.
         */
        CurveAvailabilityResponse: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "measured" | "seebeck" | "seebeck_by_band" | "chemical_potential" | "electrical_conductivity" | "electrical_conductivity_by_band" | "thermal_conductivity" | "carrier_concentration_by_band" | "lorenz_number" | "power_factor" | "hall_mobility" | "weighted_mobility";
            /** Available */
            available: boolean;
            /** Reason */
            reason?: string | null;
            /** Relative */
            relative: boolean;
        };
        /**
         * CurveChi2
         * @description χ² of the returned curves with a relative σ taken from these same curves.
         *
         *     The engine's own `chi2` keeps the σ of the best curves before its last refinement: that is the
         *     sum the fit minimised, and what its solutions, windows, standard errors and warnings are judged
         *     by. This one says how the curves shown compare with their errors and decides nothing. The two
         *     are equal for absolute errors. `chi2` is the sum of `by_quantity`; points weigh as in the
         *     engine.
         */
        CurveChi2: {
            /** Chi2 */
            chi2: number;
            /** Reduced Chi2 */
            reduced_chi2: number | null;
            /** By Quantity */
            by_quantity: {
                [key: string]: number;
            };
        };
        /** DegeneracyResponse */
        DegeneracyResponse: {
            /** Band 1 Default */
            band_1_default: number;
            /** Band 2 Default */
            band_2_default: number;
        };
        /**
         * DemoNoise
         * @description The noise added to the model's curves: V/K for S, and a relative size for rho and R_H.
         */
        DemoNoise: {
            /** Seed */
            seed: number;
            /** Seebeck V Per K */
            seebeck_v_per_k: number;
            /** Resistivity Relative */
            resistivity_relative: number;
            /** Hall Relative */
            hall_relative: number;
        };
        /**
         * DemoResponse
         * @description A parsed file, as from `POST /api/parse`, that is not a measurement of any material.
         *
         *     A client must say so, by showing `message_key` through i18n wherever the data appear.
         *     `known_issues` names the errors of the model that the data carry. `model`, `fit_mode` and
         *     `scattering` say what generated them. `true_parameters` holds values of that model, in core
         *     units, and its other parameters were at the defaults of `GET /api/models`. They are a historical
         *     DPB point filled by E_F: `POST /api/dpb/migrate` turns it into one that `POST /api/calc` takes.
         */
        DemoResponse: {
            /** Headers */
            headers?: string[] | null;
            /** Column Count */
            column_count: number;
            /** Row Count */
            row_count: number;
            /** Preview */
            preview: number[][];
            /** Preview Text */
            preview_text: string[][];
            /** Preview Si */
            preview_si: (number | null)[][];
            /** Mapping */
            mapping: components["schemas"]["ColumnRead"][];
            /** Measurements */
            measurements: {
                [key: string]: components["schemas"]["MeasurementResponse"];
            };
            /** Errors */
            errors: components["schemas"]["IssueResponse"][];
            /** Warnings */
            warnings: components["schemas"]["IssueResponse"][];
            /** Warnings Omitted */
            warnings_omitted: number;
            /** Interpolated */
            interpolated: {
                [key: string]: components["schemas"]["InterpolatedResponse"];
            };
            /** Interpolation Failed */
            interpolation_failed: ("seebeck" | "resistivity" | "hall")[];
            /** Interpolation Failure Reasons */
            interpolation_failure_reasons: {
                [key: string]: "no_overlap" | "overlap_too_short" | "fit_failed";
            };
            /**
             * Synthetic
             * @constant
             */
            synthetic: true;
            /** Message Key */
            message_key: string;
            /** Known Issues */
            known_issues: string[];
            /** Model */
            model: string;
            /** Fit Mode */
            fit_mode: string;
            /** Scattering */
            scattering: string;
            /** True Parameters */
            true_parameters: {
                [key: string]: number;
            };
            noise: components["schemas"]["DemoNoise"];
        };
        /**
         * DopingSweepRequest
         * @description The model at one temperature as in `POST /api/calc`, with the doping swept.
         *
         *     `parameters` holds every parameter of the mode in core units. The doping coordinate is the 0 K
         *     Fermi energy, or for DPB the net electron density, on a grid the core chooses.
         *     `measurements`, when sent, give the sample's own point at `temperature_k`, interpolated between
         *     the nearest measured temperatures.
         * @example {
         *       "band_1_degeneracy": 1,
         *       "band_2_degeneracy": 1,
         *       "band_configuration": "vb_cb",
         *       "carrier_type": "p",
         *       "fit_mode": "dpb_s_rho_rh",
         *       "model": "dpb",
         *       "parameterization": "explicit_potential_v1",
         *       "parameters": {
         *         "A": 44000,
         *         "B": 10,
         *         "F": 1000,
         *         "G": 1,
         *         "band_offset_k": 1160,
         *         "m1": 1.25,
         *         "mass_ratio": 4,
         *         "mu_300_k": 88.87
         *       },
         *       "points": 31,
         *       "scattering": "acPh",
         *       "temperature_k": 300
         *     }
         */
        DopingSweepRequest: {
            /** Model */
            model: string;
            /**
             * Parameterization
             * @default legacy_fermi
             * @enum {string}
             */
            parameterization?: "legacy_fermi" | "explicit_density_v1" | "explicit_fermi_v1" | "explicit_potential_v1" | "band_composition_v1";
            /** Band Configuration */
            band_configuration?: ("vb_vb" | "vb_cb" | "cb_cb") | null;
            /** Net Electron Density Per M3 */
            net_electron_density_per_m3?: number | null;
            /** Carrier Type */
            carrier_type?: ("p" | "n") | null;
            /**
             * Band Offset Slope Ev Per K
             * @default 0
             */
            band_offset_slope_ev_per_k?: number;
            /** Bands */
            bands?: components["schemas"]["BandInput"][] | null;
            /** Fit Mode */
            fit_mode: string;
            /** Scattering */
            scattering?: string | null;
            /** Parameters */
            parameters: {
                [key: string]: number;
            };
            /** Temperature K */
            temperature_k: number;
            /**
             * Points
             * @default 161
             */
            points?: number;
            /**
             * Band 1 Degeneracy
             * @default 1
             */
            band_1_degeneracy?: number;
            /**
             * Band 2 Degeneracy
             * @default 1
             */
            band_2_degeneracy?: number;
            /** Measurements */
            measurements?: {
                [key: string]: components["schemas"]["MeasurementInput"];
            };
        };
        /**
         * DopingSweepResponse
         * @description Curves along the doping coordinate, by name with its unit; null marks no value.
         *
         *     `curves` holds the coordinate (`fermi_energy_k` or `net_electron_density_per_m3`), ascending
         *     from holes to electrons, on a grid that is logarithmic in the 0 K density (about `points`
         *     points; repeats of one state and points with no result are left out),
         *     `seebeck_v_per_k`, with ρ `electrical_conductivity_s_per_m`, and with R_H
         *     `hall_concentration_per_cm3` = 1/(e|R_H|), null where R_H has the other sign than at the
         *     request's own doping or where n_H folds back towards the bipolar crossover. `spb` is one
         *     parabolic band for comparison (`spb_seebeck_v_per_k`,
         *     `spb_hall_concentration_per_cm3` and, in modes with ρ under acPh, dis or acPhDis,
         *     `spb_electrical_conductivity_s_per_m`): the density-of-states mass and σ_E0 of the first
         *     band whose carriers have the sign of the model's S, at the request's own doping; `spb_band`
         *     is that band's number from 1, null with no SPB curve.
         * @example {
         *       "core_version": "0.4.2",
         *       "curves": {
         *         "electrical_conductivity_s_per_m": [
         *           64100,
         *           32800,
         *           21000
         *         ],
         *         "hall_concentration_per_cm3": [
         *           57500000000000000000,
         *           28100000000000000000,
         *           22800000000000000000
         *         ],
         *         "net_electron_density_per_m3": [
         *           -5.98e+25,
         *           -2.1e+25,
         *           0
         *         ],
         *         "seebeck_v_per_k": [
         *           0.000135,
         *           0.000155,
         *           0.000089
         *         ]
         *       },
         *       "point": {
         *         "electrical_conductivity_s_per_m": 40000,
         *         "hall_concentration_per_cm3": 22000000000000000000,
         *         "seebeck_v_per_k": 0.00012
         *       },
         *       "spb": {
         *         "spb_electrical_conductivity_s_per_m": [
         *           1.34,
         *           6.63,
         *           49
         *         ],
         *         "spb_hall_concentration_per_cm3": [
         *           906000000000000,
         *           4490000000000000,
         *           33100000000000000
         *         ],
         *         "spb_seebeck_v_per_k": [
         *           0.00107,
         *           0.000931,
         *           0.000758
         *         ]
         *       },
         *       "spb_band": 1,
         *       "temperature_k": 300
         *     }
         */
        DopingSweepResponse: {
            /** Temperature K */
            temperature_k: number;
            /**
             * Core Version
             * @description Core software version for provenance, not certification.
             * @default 0.5.0
             */
            core_version?: string;
            /** Curves */
            curves: {
                [key: string]: (number | null)[];
            };
            /** Spb */
            spb: {
                [key: string]: (number | null)[];
            };
            /** Spb Band */
            spb_band: number | null;
            point: components["schemas"]["SamplePoint"] | null;
        };
        /**
         * EnergyDisplayResponse
         * @description How a client shows an energy that comes in K, such as a curve of μ or E(k): in `unit`, at
         *     `per_kelvin` of it for each kelvin. Temperatures stay in K.
         */
        EnergyDisplayResponse: {
            /** Unit */
            unit: string;
            /** Per Kelvin */
            per_kelvin: number;
        };
        /**
         * EngineReport
         * @description What `fit-engine-v1` did, so that a run can be repeated exactly and judged.
         *
         *     `errors` holds ε (relative) or σ in SI units (absolute) for each quantity. A relative model
         *     takes σ² = (ε·ŷ)² + a² with `error_floors` a in SI units and ŷ the best solution's curve
         *     (`sigma_from` "model"); the errors are treated as independent on every point, not as a
         *     systematic error between laboratories. `chi2`, `dof` and
         *     `reduced_chi2` (χ²/dof, None without degrees of freedom) are under that error model, with ŷ
         *     of the best curves before the last refinement; `curve_chi2` is the same with ŷ from the
         *     returned curves.
         *     `relabelled` says the best solution was mapped to the model's canonical labelling.
         *     `alternatives` lists other minima within `delta_chi2` of the best, and `varies_between_minima`
         *     the free parameters that differ between the best and an alternative by more than twice their
         *     standard error, or by more than 10 % where none is known.
         *     `starts_requested` = `starts_outside_domain` + `starts_refined` + `starts_not_reached`;
         *     `refinements_not_reached` counts the fine refinements of first-pass minima that the budget cut
         *     short or left out, so a better minimum may exist when it or `starts_not_reached` is above 0;
         *     `multistart_incomplete` is then true, and no parameter is better than weakly identified.
         *     `refinements_outside_domain` counts first-pass minima the model has no result for on every
         *     point. An alternative with status `not_refined` is a coarse minimum evaluated on every point but
         *     not refined there; refining could only lower its χ². `span_between_minima` gives, for each
         *     parameter in `varies_between_minima`, the range over the best and the alternatives, in place of
         *     its standard error, which `parameter_errors` then leaves out. `profiles` gives, for each band
         *     offset that is not fully identified, the range of values the data allow (`ProfileRange`).
         *     `band_parameters_from` "nested" says a nested DPB fit chose band 2 on a grid (`nested`); the
         *     rest of the report is the chosen two-step fit's, as for "seebeck", with the grid's parameters
         *     in `conditional_on`.
         *     `band_parameters_from` "seebeck" says the band parameters came from S, in a two-step fit: an
         *     S step (band parameters free, every band scattering alike) and then a step on all of the
         *     mode's quantities (the others free, the band parameters held). `seebeck_step` is the S step's
         *     report and `profiles` its band-offset profiles, conditional on equal scattering; χ²,
         *     alternatives and errors here are the second step's, conditional on the band parameters named
         *     in `conditional_on`.
         */
        EngineReport: {
            /**
             * Error Model
             * @enum {string}
             */
            error_model: "relative" | "absolute";
            /** Errors */
            errors: {
                [key: string]: number;
            };
            /** Relative Floor Fraction */
            relative_floor_fraction: number | null;
            /** Chi2 */
            chi2: number;
            /** Dof */
            dof: number;
            /** Reduced Chi2 */
            reduced_chi2: number | null;
            /** Adequacy */
            adequacy: {
                [key: string]: components["schemas"]["QuantityAdequacy"];
            };
            /** Seed */
            seed: number;
            /** Budget S */
            budget_s: number;
            /** Elapsed S */
            elapsed_s: number;
            /** Starts Requested */
            starts_requested: number;
            /** Starts Outside Domain */
            starts_outside_domain: number;
            /** Starts Refined */
            starts_refined: number;
            /** Starts Not Reached */
            starts_not_reached: number;
            /** Refinements Not Reached */
            refinements_not_reached: number;
            /** Best Start */
            best_start: string;
            /** Relabelled */
            relabelled: boolean;
            /** Delta Chi2 */
            delta_chi2: number;
            /** Alternatives */
            alternatives: components["schemas"]["FitAlternative"][];
            /** Varies Between Minima */
            varies_between_minima: string[];
            /** Span Between Minima */
            span_between_minima?: {
                [key: string]: [
                    number,
                    number
                ];
            };
            /** Error Floors */
            error_floors?: {
                [key: string]: number;
            };
            /**
             * Sigma From
             * @default stated
             * @enum {string}
             */
            sigma_from?: "model" | "stated";
            /**
             * Multistart Incomplete
             * @default false
             */
            multistart_incomplete?: boolean;
            /**
             * Refinements Outside Domain
             * @default 0
             */
            refinements_outside_domain?: number;
            /** Profiles */
            profiles?: {
                [key: string]: components["schemas"]["ProfileRange"];
            };
            /**
             * Band Parameters From
             * @default joint
             * @enum {string}
             */
            band_parameters_from?: "joint" | "seebeck" | "nested";
            seebeck_step?: components["schemas"]["EngineReport"] | null;
            /**
             * Conditional On
             * @default []
             */
            conditional_on?: string[];
            nested?: components["schemas"]["NestedGrid"] | null;
            curve_chi2?: components["schemas"]["CurveChi2"] | null;
        };
        /**
         * ErrorDetail
         * @description One problem in a request. `location` is the path to it, such as `["body", "points", 3]`.
         */
        ErrorDetail: {
            /** Location */
            location: (string | number)[];
            /** Code */
            code: string;
            /** Message */
            message: string;
        };
        /**
         * ErrorResponse
         * @description The body of every error response.
         *
         *     `details` holds at most 50 problems, and `details_omitted` counts any more, left out.
         */
        ErrorResponse: {
            /** Code */
            code: string;
            /** Message */
            message: string;
            /** Details */
            details: components["schemas"]["ErrorDetail"][];
            /** Details Omitted */
            details_omitted?: number | null;
        };
        /**
         * FeedbackAttachment
         * @description A file, base64-encoded. The server makes `name` safe for a path in the repository.
         */
        FeedbackAttachment: {
            /** Name */
            name: string;
            /** Content Base64 */
            content_base64: string;
        };
        /** FeedbackRequest */
        FeedbackRequest: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "bug" | "idea" | "question";
            /** Title */
            title: string;
            /** Description */
            description: string;
            /** Email */
            email: string;
            /** Page */
            page?: string | null;
            /** App Version */
            app_version?: string | null;
            /**
             * Attachments
             * @default []
             */
            attachments?: components["schemas"]["FeedbackAttachment"][];
        };
        /**
         * FeedbackResponse
         * @description The issue the report became.
         * @example {
         *       "issue_number": 400,
         *       "issue_url": "https://github.com/pdasya/seeband-web/issues/400"
         *     }
         */
        FeedbackResponse: {
            /** Issue Number */
            issue_number: number;
            /** Issue Url */
            issue_url: string;
            /**
             * Attachments Stored
             * @default true
             */
            attachments_stored?: boolean;
        };
        /**
         * FermiEnergyPoint
         * @description A point filled by `fermi_energy`, E_F at 0 K, of SPB, SKB, explicit DPB
         *     (`explicit_fermi_v1`), TPB or Kane + parabolic bands, with every parameter of the
         *     mode in core units, as in a curve.
         *
         *     `bounds` holds the fit bounds of E_F, to convert with it, and `held` the names of the parameters
         *     that keep their value in the fit.
         * @example {
         *       "bounds": {
         *         "lower": 100,
         *         "upper": 1000
         *       },
         *       "fit_mode": "spb_s",
         *       "model": "spb",
         *       "parameters": {
         *         "band_mass": 1.01,
         *         "fermi_energy": 420
         *       }
         *     }
         */
        FermiEnergyPoint: {
            /** Model */
            model: string;
            /**
             * Parameterization
             * @default legacy_fermi
             * @enum {string}
             */
            parameterization?: "legacy_fermi" | "explicit_density_v1" | "explicit_fermi_v1" | "explicit_potential_v1" | "band_composition_v1";
            /** Band Configuration */
            band_configuration?: ("vb_vb" | "vb_cb" | "cb_cb") | null;
            /** Net Electron Density Per M3 */
            net_electron_density_per_m3?: number | null;
            /** Carrier Type */
            carrier_type?: ("p" | "n") | null;
            /**
             * Band Offset Slope Ev Per K
             * @default 0
             */
            band_offset_slope_ev_per_k?: number;
            /** Bands */
            bands?: components["schemas"]["BandInput"][] | null;
            /** Fit Mode */
            fit_mode: string;
            /** Parameters */
            parameters: {
                [key: string]: number;
            };
            /**
             * Band 1 Degeneracy
             * @default 1
             */
            band_1_degeneracy?: number;
            /**
             * Band 2 Degeneracy
             * @default 1
             */
            band_2_degeneracy?: number;
            bounds?: components["schemas"]["BoundsInput"] | null;
            /** Held */
            held?: string[];
        };
        /**
         * FitAlternative
         * @description Another distinct minimum, within the stated Δχ² of the best, in core units.
         */
        FitAlternative: {
            /** Parameters */
            parameters: {
                [key: string]: number;
            };
            /** Chi2 */
            chi2: number;
            /** Status */
            status: string;
            /** Start */
            start: string;
        };
        /**
         * FitApiRequest
         * @description What to fit.
         *
         *     `start` holds every parameter of the mode in core units, including those of other scattering
         *     types. C and D are required only for mixed transport.
         *     `bounds` holds the bounds the researcher accepted for every fitted parameter that is not held,
         *     in core units. A request must name them all, even where they equal the description's
         *     `fit_bounds`, so that no fit runs on bounds nobody chose; a bound the description does not let
         *     change must be sent as it stands there. `band_1_degeneracy` and `band_2_degeneracy`, the valley
         *     multiplicities N1 and N2, are required by a mode with `degeneracy` for the same reason, and a
         *     mode without one takes only 1 or none. Accepting them says what the fit assumes, not that the
         *     model describes the sample.
         *     `measurements` holds each quantity of the mode, and only points from `min_temperature_k` to
         *     `max_temperature_k`, inclusive, enter the fit. `extrapolated` says that interpolation made up
         *     some of these points, so that the result says so too.
         *
         *     `held` names fitted parameters to keep at their start values: the fit finds only the others.
         *     A name the mode does not fit, for the scattering type, or every fitted parameter, is refused.
         *
         *     Every model fits with `fit-engine-v1`, the default. Explicit DPB with a fixed n − p also takes
         *     `verified-sequential-v2`, which does not fit `mu_300_k`. The engine solves one bounded
         *     least-squares problem over every quantity of the mode, each residual divided by the stated error
         *     of its point. The error is relative by default, `relative_errors` (S 0.05, rho 0.05, R_H 0.10 of
         *     the model's value, added in quadrature to an absolute floor: 1 µV/K for S, 2 % of the largest
         *     |R_H|, and 1 % of the largest magnitude times ε); a quantity left out takes its default. These
         *     errors are treated as independent on every point. With interpolated data, `measured_points`
         *     gives each quantity's measured point count in the range, and the fit counts the quantity as that
         *     many points; `verified-sequential-v2` takes it too, for its identifiability check and
         *     `diagnostics.stated_errors`. `error_scales` instead gives absolute errors in SI units, for every
         *     quantity of the mode. The engine refines the researcher's start and `starts` Latin-hypercube
         *     points (default 8, seed `seed`, default 1) within one time budget of `budget_s` seconds (default
         *     150), and reports `budget_reached` with the best point reached when it runs out. `accepted`
         *     records the error model, budget, starts and seed; `diagnostics.engine` holds χ², χ²/dof,
         *     residual runs per quantity, the start counts, other minima within the stated Δχ², and for each
         *     band offset that is not fully identified the range of values within that Δχ² from its χ²
         *     profile, which takes up to 20 s more of the budget. `band_parameters_from` `seebeck` fits an S +
         *     ρ or S + ρ + R_H on the engine in two steps, in desktop SeeBand's order: S alone sets the band
         *     parameters with every band scattering alike, and their statuses, errors and profiles come from
         *     that step; then all quantities set the rest with those held. The band parameters are the filling
         *     (SPB), m₂/m₁, the band offset and the filling (explicit DPB, with B = G = 1 and C = D in the S
         *     step), the filling, the band offsets and mass ratios (TPB, with bᵢ = 1 and equal rᵢ), the
         *     filling and the Kane gap (SKB), and the filling, the offset, the mass ratio
         *     and the Kane gap (Kane + parabolic, with b₂ = 1); ionized
         *     impurities keep the start's weights, held weights keep their value, and where the bounds exclude
         *     an equal weight the S step takes the nearest allowed one. Band masses that only
         *     set n come from R_H. `nested` (explicit DPB S + ρ or S + ρ + R_H on the engine) fits band 1
         *     alone with band 2 far away, then runs the two-step fit from each band 2 layout that the neural
         *     start net proposes from the curves (`neural_band_fit`), refines the best, and keeps the one
         *     with the lowest χ² of S and R_H, or the one-band fit when band 2 does not pay for itself; its
         *     `diagnostics.engine.nested.search` is `net`. TPB S + ρ (+ R_H) does the same on a grid of band
         *     offsets and mass ratios for bands 2 and 3, one band at a time, and KPB S + ρ (+ R_H) for the
         *     band that is not the anchor (the band of the majority type), with E_K as requested
         *     (`nested_three_band_fit`). It streams one event per layout or grid point, with no stage. With
         *     the filling held it searches no layouts, as they would move it: it fits and streams as
         *     `seebeck`, and `diagnostics.engine` reports the fit that ran, `seebeck` or, with no band
         *     parameter left to fit, `joint`. `joint`, the default, fits every quantity at once,
         *     and is the only choice for other fits (S-only, other algorithms). Other algorithms
         *     take none of these but `measured_points`.
         * @example {
         *       "band_1_degeneracy": 1,
         *       "band_2_degeneracy": 1,
         *       "band_configuration": "vb_cb",
         *       "bounds": {
         *         "band_offset_k": {
         *           "lower": 0,
         *           "upper": 4000
         *         },
         *         "mass_ratio": {
         *           "lower": 0.1,
         *           "upper": 10
         *         },
         *         "mu_300_k": {
         *           "lower": -23209,
         *           "upper": 23209
         *         }
         *       },
         *       "fit_mode": "dpb_s",
         *       "max_temperature_k": 500,
         *       "measurements": {
         *         "seebeck": {
         *           "temperature_k": [
         *             100,
         *             200,
         *             300,
         *             400,
         *             500
         *           ],
         *           "values": [
         *             0.0002,
         *             0.00023,
         *             0.000089,
         *             0.000038,
         *             0.000021
         *           ]
         *         }
         *       },
         *       "min_temperature_k": 100,
         *       "model": "dpb",
         *       "parameterization": "explicit_potential_v1",
         *       "start": {
         *         "band_offset_k": 1000,
         *         "m1": 1,
         *         "mass_ratio": 1.01,
         *         "mu_300_k": 372.6
         *       }
         *     }
         */
        FitApiRequest: {
            /** Model */
            model: string;
            /**
             * Parameterization
             * @default legacy_fermi
             * @enum {string}
             */
            parameterization?: "legacy_fermi" | "explicit_density_v1" | "explicit_fermi_v1" | "explicit_potential_v1" | "band_composition_v1";
            /** Band Configuration */
            band_configuration?: ("vb_vb" | "vb_cb" | "cb_cb") | null;
            /** Net Electron Density Per M3 */
            net_electron_density_per_m3?: number | null;
            /** Carrier Type */
            carrier_type?: ("p" | "n") | null;
            /**
             * Band Offset Slope Ev Per K
             * @default 0
             */
            band_offset_slope_ev_per_k?: number;
            /** Bands */
            bands?: components["schemas"]["BandInput"][] | null;
            /** Fit Mode */
            fit_mode: string;
            /** Scattering */
            scattering?: string | null;
            /** Start */
            start: {
                [key: string]: number;
            };
            /** Bounds */
            bounds?: {
                [key: string]: components["schemas"]["BoundsInput"];
            };
            /** Min Temperature K */
            min_temperature_k: number;
            /** Max Temperature K */
            max_temperature_k: number;
            /** Band 1 Degeneracy */
            band_1_degeneracy?: number | null;
            /** Band 2 Degeneracy */
            band_2_degeneracy?: number | null;
            /**
             * Extrapolated
             * @default false
             */
            extrapolated?: boolean;
            /** Held */
            held?: string[];
            /** Measurements */
            measurements: {
                [key: string]: components["schemas"]["MeasurementInput"];
            };
            /**
             * Algorithm
             * @default fit-engine-v1
             * @enum {string}
             */
            algorithm?: "verified-sequential-v2" | "joint-least-squares-v1" | "fit-engine-v1";
            /** Error Scales */
            error_scales?: {
                [key: string]: number;
            } | null;
            /** Relative Errors */
            relative_errors?: {
                [key: string]: number;
            } | null;
            /** Budget S */
            budget_s?: number | null;
            /** Starts */
            starts?: number | null;
            /** Seed */
            seed?: number | null;
            /** Measured Points */
            measured_points?: {
                [key: string]: number;
            } | null;
            /**
             * Band Parameters From
             * @default joint
             * @enum {string}
             */
            band_parameters_from?: "joint" | "seebeck" | "nested";
        };
        /**
         * FitDiagnostics
         * @description Numerical diagnostics, separate from physical adequacy and uncertainty.
         *
         *     `optimality` is the normalized projected gradient at the returned parameters,
         *     in scaled stage coordinates. Conditional objective-reduction audits also have
         *     to pass before `stage_consistent` can be true.
         *
         *     `identifiability` is the local assessment of `seeband_core.identifiability` over every fitted
         *     quantity together, for a converged fit only; None otherwise.
         *
         *     `bound_limited` names the parameters at a bound of a converged fit whose bound is active (#325):
         *     the objective of the stage that fits each still falls past the bound, with the other parameters
         *     held, by more than the stationarity tolerance. The fit stopped where the bound holds it, a
         *     conditional stage optimum, not necessarily the best fit inside the bounds. Other stages can
         *     get worse past the bound, and with noisy data noise alone can make a bound active.
         *
         *     `stated_errors` is χ² under the documented default errors for a verified fit that ended at
         *     curves it could calculate (see `StatedErrorChi2`); None for the engine, which reports its own.
         */
        FitDiagnostics: {
            /** Termination */
            termination: string;
            /** Stage Consistent */
            stage_consistent: boolean;
            /** Objectives */
            objectives: {
                [key: string]: number;
            };
            /** Optimality */
            optimality: {
                [key: string]: number;
            };
            /** Evaluations */
            evaluations: number;
            /** Recoveries */
            recoveries: number;
            /** Residuals */
            residuals: {
                [key: string]: components["schemas"]["ResidualDiagnostics"];
            };
            /** Unidentified */
            unidentified: string[];
            /**
             * Uncertainty
             * @default not_assessed
             * @constant
             */
            uncertainty?: "not_assessed";
            /**
             * Residual Adequacy
             * @default not_assessed
             * @constant
             */
            residual_adequacy?: "not_assessed";
            identifiability?: components["schemas"]["Identifiability"] | null;
            /**
             * Bound Limited
             * @default []
             */
            bound_limited?: string[];
            engine?: components["schemas"]["EngineReport"] | null;
            stated_errors?: components["schemas"]["StatedErrorChi2"] | null;
        };
        /**
         * FitDone
         * @description The last event of a fit that ended, whatever its `status`.
         */
        FitDone: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            type: "done";
            result: components["schemas"]["FitResponse"];
        };
        /**
         * FitError
         * @description The last event of a fit with no result: `fit_timeout`, `fit_process_died` or `fit_failed`.
         */
        FitError: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            type: "error";
            error: components["schemas"]["ErrorResponse"];
        };
        /**
         * FitIteration
         * @description Progress of an iterative fit, in core units. A single-pass mode sends none.
         *
         *     `parameters` holds every parameter of the mode, in the form of a final result. One fitted after
         *     the loop, such as m1, keeps its start value here. A value that is not finite is null.
         */
        FitIteration: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            type: "iteration";
            /** Iteration */
            iteration: number;
            /** Parameters */
            parameters: {
                [key: string]: number | null;
            };
            /** Chi2 */
            chi2?: number | null;
            /** Stage */
            stage?: ("quick" | "all" | "final" | "result") | null;
            /** Elapsed S */
            elapsed_s?: number | null;
            /** Start */
            start?: string | null;
        };
        /**
         * FitModeResponse
         * @description One way of fitting a model.
         *
         *     A client must not offer a mode with `disabled`. `disabled_by` names the `known_issues` that say
         *     why. `iterative` tells whether an iteration count means anything. `max_iterations` is the most
         *     sweeps an iterative fit takes, and a request cannot change it.
         *     `scattering` is empty when a mode has no choice of scattering. `stages` are the solver runs of
         *     a fit, in their order. `band_2_edge` names the parameter whose core value is the edge of band 2
         *     above that of band 1, in K, and is left out for a mode with one band.
         *     `parameter_overrides` replaces or appends parameters by name for the selected scattering
         *     before filtering applicability. Missing overrides preserve the base parameter metadata.
         */
        FitModeResponse: {
            /** Id */
            id: string;
            /** Quantities */
            quantities: ("seebeck" | "resistivity" | "hall")[];
            /** Parameters */
            parameters: components["schemas"]["ParameterResponse"][];
            /** Parameter Overrides */
            parameter_overrides?: {
                [key: string]: components["schemas"]["ParameterResponse"][];
            };
            /** Scattering */
            scattering: string[];
            /** Default Scattering */
            default_scattering?: string | null;
            /** Iterative */
            iterative: boolean;
            /** Max Iterations */
            max_iterations?: number | null;
            degeneracy?: components["schemas"]["DegeneracyResponse"] | null;
            /** Curve Kinds */
            curve_kinds: ("measured" | "seebeck" | "seebeck_by_band" | "chemical_potential" | "electrical_conductivity" | "electrical_conductivity_by_band" | "thermal_conductivity" | "carrier_concentration_by_band" | "lorenz_number" | "power_factor" | "hall_mobility" | "weighted_mobility")[];
            /** Curves */
            curves: components["schemas"]["CurveAvailabilityResponse"][];
            /** Disabled */
            disabled: boolean;
            /** Disabled By */
            disabled_by: string[];
            /** Known Issues */
            known_issues: components["schemas"]["KnownIssueResponse"][];
            /** Stages */
            stages: components["schemas"]["FitStageResponse"][];
            /** Band 2 Edge */
            band_2_edge?: string | null;
        };
        /**
         * FitResponse
         * @description The outcome of a fit, in core units.
         *
         *     `converged` means numerical termination, not physical adequacy or identification.
         *     `stalled` is a usable endpoint that did not converge. `iteration_limit`
         *     is not a converged result. `not_determined` comes only from `fit-engine-v1`: the
         *     solver converged, but a parameter is not determined (a flat direction near the result, a
         *     relative error above 100 %, or another minimum within Δχ² that
         *     puts it elsewhere), with message "Parameters not uniquely determined".
         *     `budget_reached`, also only from `fit-engine-v1`, returns the best point reached when the
         *     time budget ran out. `failed` returns the start values, with fixed text in `message`.
         *     `iterations` is left out for a single-pass mode. A value that is not finite is null.
         *
         *     `parameter_errors` is empty for `verified-sequential-v2`: it reports uncertainty as
         *     `not_assessed`, and does not manufacture zero errors for profiled or unidentified parameters.
         *     For `fit-engine-v1` it holds the local standard error of each assessed parameter of a
         *     converged fit, under the stated errors scaled up by the residuals where those are larger.
         *     `at_bounds` names fitted parameters that ended at a bound, which may be what set them.
         *     `known_issues` names known errors that apply, as in `GET /api/models`. `held` names the
         *     parameters the request held, which come back as sent, with no error and no at-bound mark; the
         *     errors of the others hold the held values exact. A held value outside its bounds fails as a
         *     start would. Holding m1, or the SPB Hall mass, skips the R_H stage.
         *
         *     `parameter_status` says how the fit found each parameter in `parameters`, the first that
         *     applies of: `held`; `fixed`, not fitted in this mode or scattering; `not_assessed`, a failed
         *     fit or a stage it never reached; `at_bound`; `not_assessed`, a stage with no more points than
         *     parameters; `not_determined`, the data do not depend on
         *     it, or a converged fit's identifiability assessment found a rank-deficient direction or a
         *     relative standard error above 100 %; `not_assessed`, any other of a fit that did not converge;
         *     `did_not_move`, within 1e-9 relative of its start; `weakly_identified`, a relative standard
         *     error above 10 %, one above half the bound width, or |correlation| above 0.99; and
         *     `estimated`, which means only that no signal said otherwise. None says that a value is right.
         *     `diagnostics.identifiability` holds that assessment for a converged verified fit: the joint
         *     Jacobian's singular values, local Gauss–Newton standard errors under a noise level estimated
         *     from each quantity's residuals, and correlations, conditional on parameters at a bound or
         *     held. These are not confidence intervals.
         *     `uncertainty` is `not_assessed` for every fit until confidence intervals exist (#182).
         *
         *     `accepted` holds the bounds and valley multiplicities the request accepted.
         * @example {
         *       "algorithm": "fit-engine-v1",
         *       "at_bounds": [],
         *       "core_version": "0.5.0",
         *       "held": [],
         *       "known_issues": [],
         *       "parameter_errors": {},
         *       "parameter_status": {
         *         "band_offset_k": "estimated",
         *         "m1": "fixed",
         *         "mass_ratio": "estimated",
         *         "mu_300_k": "estimated"
         *       },
         *       "parameters": {
         *         "band_offset_k": 910,
         *         "m1": 1,
         *         "mass_ratio": 0.57,
         *         "mu_300_k": 554.6
         *       },
         *       "status": "converged",
         *       "uncertainty": "not_assessed"
         *     }
         */
        FitResponse: {
            /** Parameters */
            parameters: {
                [key: string]: number | null;
            };
            /**
             * Core Version
             * @description Core software version for provenance, not certification.
             * @default 0.5.0
             */
            core_version?: string;
            /**
             * Status
             * @enum {string}
             */
            status: "converged" | "iteration_limit" | "stopped" | "failed" | "stalled" | "not_determined" | "budget_reached";
            /** Iterations */
            iterations?: number | null;
            /** Message */
            message?: string | null;
            /** Parameter Errors */
            parameter_errors: {
                [key: string]: number;
            };
            /** At Bounds */
            at_bounds: string[];
            /** Known Issues */
            known_issues: string[];
            /** Held */
            held: string[];
            /**
             * Algorithm
             * @default verified-sequential-v2
             * @enum {string}
             */
            algorithm?: "verified-sequential-v2" | "joint-least-squares-v1" | "fit-engine-v1";
            diagnostics?: components["schemas"]["FitDiagnostics"] | null;
            /** Parameter Status */
            parameter_status: {
                [key: string]: "fixed" | "held" | "estimated" | "at_bound" | "not_determined" | "weakly_identified" | "did_not_move" | "not_assessed";
            };
            /**
             * Uncertainty
             * @default not_assessed
             * @constant
             */
            uncertainty?: "not_assessed";
            accepted?: components["schemas"]["AcceptedAssumptions"] | null;
            /**
             * Derived
             * @default {}
             */
            derived?: {
                [key: string]: number;
            };
            /**
             * Derived Mu 0 K
             * @description The chemical potential at 0 K of a fit filled by `mu_300_k` or a fixed n − p, in K from the edge of band 1: E_F, or the middle of the gap where n = p. Left out of a failed fit and one with a slope of the band offset.
             */
            derived_mu_0_k?: number | null;
        };
        /**
         * FitStageResponse
         * @description One solver run of a fit: the quantity it fits, and the parameters it finds.
         *
         *     `repeats` marks a stage of the loop of an iterative mode, which runs once in each iteration.
         *     `parameters` names every parameter the stage can find; the scattering decides which of them
         *     a fit has.
         */
        FitStageResponse: {
            /**
             * Quantity
             * @enum {string}
             */
            quantity: "seebeck" | "resistivity" | "hall";
            /** Parameters */
            parameters: string[];
            /** Repeats */
            repeats: boolean;
        };
        /**
         * FitStarted
         * @description The fit has left the queue, and its process is starting.
         */
        FitStarted: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            type: "started";
        };
        /**
         * GuessFound
         * @description A guess.
         *
         *     `start_values` holds what to use, by the parameter names of `GET /api/models`, in core units as
         *     in `core_range`: `m_eff` is dimensionless, `band_gap` and `fermi_energy` are in K. They are
         *     rounded and limited as the desktop's sliders do, so they lie in `core_range` of every mode of
         *     the model. Other parameters keep their values. Those of DPB are a historical point filled by
         *     E_F, which `POST /api/dpb/migrate` converts. With the warning `m_eff_rounds_to_zero`, `m_eff`
         *     is 0, which has no curve, and a fit from it fails, so a client should not use it as it is.
         */
        GuessFound: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            status: "guess";
            net_range: components["schemas"]["NetRange"];
            prediction: components["schemas"]["Prediction"];
            /** Start Values */
            start_values: {
                [key: string]: number;
            };
            /** Warnings */
            warnings: ("unsorted_temperature" | "underdetermined_fit" | "m_eff_rounds_to_zero" | "estimate_at_bound" | "large_estimate_residual")[];
        };
        /**
         * GuessNoNet
         * @description No net fits the actual minimum and maximum temperatures.
         *
         *     Legacy first/last fields report the minimum/maximum. Keep the current values.
         */
        GuessNoNet: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            status: "no_net";
            /**
             * Reason
             * @constant
             */
            reason: "temperature_span";
            /** First Temperature K */
            first_temperature_k: number;
            /** Last Temperature K */
            last_temperature_k: number;
            /** Available Ranges */
            available_ranges: components["schemas"]["NetRange"][];
            /** Warnings */
            warnings: ("unsorted_temperature" | "underdetermined_fit" | "m_eff_rounds_to_zero" | "estimate_at_bound" | "large_estimate_residual")[];
        };
        /**
         * GuessNotFinite
         * @description The net ran, but a value of its prediction is not finite, so there is nothing to use.
         *
         *     The prediction is left out, as JSON has no such numbers. A client should keep its values.
         */
        GuessNotFinite: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            status: "not_finite";
            net_range: components["schemas"]["NetRange"];
            /** Warnings */
            warnings: ("unsorted_temperature" | "underdetermined_fit" | "m_eff_rounds_to_zero" | "estimate_at_bound" | "large_estimate_residual")[];
        };
        /**
         * GuessRequest
         * @description Measured Seebeck data, in V/K, with all rows of the data.
         *
         *     Unlike `POST /api/calc`, this takes every row and not only the fit range, as the desktop does.
         *     The net is chosen from actual Tmin/Tmax; paired rows are sorted before preparing its input.
         * @example {
         *       "model": "dpb",
         *       "seebeck_v_per_k": [
         *         -0.000008983,
         *         -0.00005032,
         *         -0.00007751,
         *         -0.00009938,
         *         -0.0001174,
         *         -0.0001202,
         *         -0.0001046,
         *         -0.00008192,
         *         -0.0000619,
         *         -0.000047
         *       ],
         *       "temperature_k": [
         *         25,
         *         100,
         *         175,
         *         250,
         *         325,
         *         400,
         *         475,
         *         550,
         *         625,
         *         700
         *       ]
         *     }
         */
        GuessRequest: {
            /** Model */
            model: string;
            /**
             * Parameterization
             * @default legacy_fermi
             * @enum {string}
             */
            parameterization?: "legacy_fermi" | "explicit_density_v1" | "explicit_fermi_v1" | "explicit_potential_v1" | "band_composition_v1";
            /** Band Configuration */
            band_configuration?: ("vb_vb" | "vb_cb" | "cb_cb") | null;
            /** Net Electron Density Per M3 */
            net_electron_density_per_m3?: number | null;
            /** Carrier Type */
            carrier_type?: ("p" | "n") | null;
            /**
             * Band Offset Slope Ev Per K
             * @default 0
             */
            band_offset_slope_ev_per_k?: number;
            /** Bands */
            bands?: components["schemas"]["BandInput"][] | null;
            /** Scattering */
            scattering?: string | null;
            /**
             * Filling
             * @description The filling to estimate for SPB: `fermi_energy`, or `mu_300_k` for `chemical_potential`. The neural net gives E_F only.
             * @default fermi_energy
             * @enum {string}
             */
            filling?: "fermi_energy" | "chemical_potential";
            /** Temperature K */
            temperature_k: number[];
            /** Seebeck V Per K */
            seebeck_v_per_k: number[];
        };
        /** GuessUnsupported */
        GuessUnsupported: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            status: "unsupported";
            /**
             * Reason
             * @enum {string}
             */
            reason: "sign_change" | "too_few_temperatures" | "zero_seebeck" | "scattering_not_supported";
            /** Warnings */
            warnings: ("unsorted_temperature" | "underdetermined_fit" | "m_eff_rounds_to_zero" | "estimate_at_bound" | "large_estimate_residual")[];
        };
        /**
         * HealthResponse
         * @example {
         *       "core_version": "0.5.0",
         *       "status": "ok",
         *       "version": "1.0.0"
         *     }
         */
        HealthResponse: {
            /**
             * Status
             * @constant
             */
            status: "ok";
            /** Version */
            version: string;
            /**
             * Commit
             * @description The commit the API was built from, with -dirty for uncommitted changes, or null if unknown. For provenance.
             */
            commit?: string | null;
            /**
             * Core Version
             * @description Core software version for provenance, not certification.
             * @default 0.5.0
             */
            core_version?: string;
        };
        /**
         * Identifiability
         * @description Local identifiability at a fit result; see `seeband_core.identifiability`.
         *
         *     `parameters` names the columns of the Jacobian, in order, after leaving out parameters at a
         *     bound. `singular_values` are those of the full column-scaled, standardised Jacobian, largest
         *     first. `correlations` is over the parameters left after the rank test, in `assessed` order, and
         *     is empty when there are fewer than two. `noise` is the standard deviation of each quantity, in
         *     its core unit, under `residual_rms_per_quantity`; under `stated_errors_scaled_by_residuals` it
         *     is the dimensionless factor (at least 1) on that quantity's stated errors.
         */
        Identifiability: {
            /** Parameters */
            parameters: string[];
            /** Singular Values */
            singular_values: number[];
            /** Rank Deficient */
            rank_deficient: boolean;
            /**
             * Noise Model
             * @enum {string}
             */
            noise_model: "residual_rms_per_quantity" | "stated_errors_scaled_by_residuals";
            /** Noise */
            noise: {
                [key: string]: number;
            };
            /** Errors Assessed */
            errors_assessed: boolean;
            /** Assessed */
            assessed: string[];
            /** Correlations */
            correlations: number[][];
            /** By Parameter */
            by_parameter: {
                [key: string]: components["schemas"]["ParameterIdentifiability"];
            };
            /**
             * By Temperature
             * @default []
             */
            by_temperature?: components["schemas"]["TemperatureRange"][];
        };
        /**
         * InterpolatedResponse
         * @description A quantity on the interpolation grid. `null` marks a value that is not finite.
         *
         *     `range_limited` means the requested range extends beyond this quantity's measured range.
         *     `extrapolated` is retained for compatibility and is false for new server results.
         *     `measured_points_in_range` counts source points in the requested range; zero can occur between
         *     sparse measurements. `underdetermined` means that the data do not set the polynomial.
         */
        InterpolatedResponse: {
            /** Temperature K */
            temperature_k: number[];
            /** Values */
            values: (number | null)[];
            /** Extrapolated */
            extrapolated: boolean;
            /** Range Limited */
            range_limited: boolean;
            /** Measured Points In Range */
            measured_points_in_range: number;
            /** Underdetermined */
            underdetermined: boolean;
        };
        /** InterpolationRange */
        InterpolationRange: {
            /** Min Temperature K */
            min_temperature_k: number;
            /** Max Temperature K */
            max_temperature_k: number;
        };
        /**
         * IssueResponse
         * @description A problem in the data, as a code a client translates, in `input-data.md` of the core.
         *
         *     `line` counts every line of the text from 1, and `column` from 0. `direction` says, for
         *     `implausible_magnitude`, whether the largest |value| is `above` the quantity's upper limit or
         *     `below` its lower one. No issue carries a measured value.
         */
        IssueResponse: {
            /**
             * Code
             * @enum {string}
             */
            code: "no_data" | "wrong_encoding" | "line_too_long" | "too_many_problems" | "too_few_columns" | "wrong_column_count" | "missing_value" | "not_numeric" | "not_finite" | "decimal_comma" | "mixed_decimals" | "thousands_comma" | "too_few_rows" | "missing_temperature" | "non_positive_temperature" | "negative_resistivity" | "non_positive_conductivity" | "resistivity_and_conductivity" | "repeated_role" | "unit_not_allowed" | "preamble_skipped" | "header_mismatch" | "unit_differs" | "repeated_header" | "columns_need_assigning" | "expected_not_found" | "no_quantity" | "few_rows" | "unsorted_temperature" | "duplicate_temperature" | "unit_assumed" | "implausible_magnitude";
            /** Line */
            line?: number | null;
            /** Column */
            column?: number | null;
            /** Direction */
            direction?: ("above" | "below") | null;
        };
        /**
         * KnownIssueResponse
         * @description A known error of the calculations in this mode. Clients show `message_key` through i18n.
         *
         *     Empty `scattering` means every type. `curve_kinds` lists the curves it applies to, and empty
         *     means none. Empty `columns` means every curve of those kinds. `condition`, if present, limits it
         *     to some inputs. `fixed_by` is the issue in this repository that removes it.
         */
        KnownIssueResponse: {
            /** Id */
            id: string;
            /**
             * Severity
             * @enum {string}
             */
            severity: "disabled" | "unreliable" | "caution";
            /** Message Key */
            message_key: string;
            /** Fixed By */
            fixed_by: string;
            /** Scattering */
            scattering: string[];
            /** Curve Kinds */
            curve_kinds: ("measured" | "seebeck" | "seebeck_by_band" | "chemical_potential" | "electrical_conductivity" | "electrical_conductivity_by_band" | "thermal_conductivity" | "carrier_concentration_by_band" | "lorenz_number" | "power_factor" | "hall_mobility" | "weighted_mobility")[];
            /** Columns */
            columns: string[];
            /** Affects Fit */
            affects_fit: boolean;
            /** Condition */
            condition?: ("collapsed_m_eff" | "fermi_energy_in_gap" | "fermi_energy_outside_band" | "interpolation_extrapolated" | "fit_result") | null;
        };
        /** LegacyDpbPoint */
        LegacyDpbPoint: {
            /** Parameters */
            parameters: {
                [key: string]: number;
            };
            /** M1 */
            m1: number;
            /** Band 1 Degeneracy */
            band_1_degeneracy: number;
            /** Band 2 Degeneracy */
            band_2_degeneracy: number;
        };
        /**
         * MeasuredPointsResponse
         * @description Points made from measurements alone, at their temperatures. Null marks one with no value.
         */
        MeasuredPointsResponse: {
            /** Temperature K */
            temperature_k: number[];
            /** Values */
            values: (number | null)[];
        };
        /**
         * MeasurementInput
         * @description Measured points, with values in V/K for S, ohm m for rho and m^3/C for R_H.
         */
        MeasurementInput: {
            /** Temperature K */
            temperature_k: number[];
            /** Values */
            values: number[];
        };
        /**
         * MeasurementResponse
         * @description Measured data sorted by temperature, in V/K, ohm m or m^3/C, and its size and range.
         *
         *     `loaded_as` is what the text held: the quantity itself, or `conductivity` for a resistivity
         *     that the core computed as 1/sigma from a column of sigma. Its interpolation, fits and RMSE all
         *     use that resistivity.
         */
        MeasurementResponse: {
            /** Temperature K */
            temperature_k: number[];
            /** Values */
            values: number[];
            /** Points */
            points: number;
            /** Min Temperature K */
            min_temperature_k: number;
            /** Max Temperature K */
            max_temperature_k: number;
            /**
             * Loaded As
             * @enum {string}
             */
            loaded_as: "seebeck" | "resistivity" | "conductivity" | "hall";
        };
        /**
         * ModelResponse
         * @description A model. `name` is English text, for a client to fall back on.
         *
         *     `has_initial_guess` says that `POST /api/guess` gives start values for this model.
         */
        ModelResponse: {
            /** Id */
            id: string;
            /** Name */
            name: string;
            /** Default Min Temperature K */
            default_min_temperature_k: number;
            /** Default Max Temperature K */
            default_max_temperature_k: number;
            /** Default Curve Points */
            default_curve_points: number;
            /** Has Initial Guess */
            has_initial_guess: boolean;
            /** Fit Modes */
            fit_modes: components["schemas"]["FitModeResponse"][];
        };
        /** ModelsResponse */
        ModelsResponse: {
            /** Models */
            models: components["schemas"]["ModelResponse"][];
            energy_display: components["schemas"]["EnergyDisplayResponse"];
        };
        /**
         * NestedGrid
         * @description How a nested explicit DPB fit (`band_parameters_from` "nested") chose band 2.
         *
         *     `points` grid layouts of band 2's offset and mass ratio were fitted in two steps, over
         *     `searched` (offset in K, ratio) per parameter, and `refined` of the best grid valleys were
         *     refined between their grid neighbours. `chi2_far` is the χ² of S (+ R_H) of the fit with band 2
         *     far away, and `chi2_chosen` that of the choice; band 2 is kept (`band_2_kept`) when it lowers
         *     that χ² by more than `chi2_threshold` (3 ln N times max(1, χ²/ν) of the choice). `window`
         *     gives, for each grid parameter of a kept band 2, the range from the grid neighbour below to the
         *     one above the values (grid and choice) whose χ² is within the window of the choice, since the
         *     window can reach up to one grid step past them; empty when band 2 is not kept. `window_open`
         *     says, per end, that the window reached the end of the searched grid, so the range is open
         *     there. `elapsed_s` is the whole fit's time.
         */
        NestedGrid: {
            /** Points */
            points: number;
            /** Refined */
            refined: number;
            /** Band 2 Kept */
            band_2_kept: boolean;
            /** Chi2 Far */
            chi2_far: number;
            /** Chi2 Chosen */
            chi2_chosen: number;
            /** Chi2 Threshold */
            chi2_threshold: number;
            /** Searched */
            searched: {
                [key: string]: [
                    number,
                    number
                ];
            };
            /** Window */
            window: {
                [key: string]: [
                    number,
                    number
                ];
            };
            /** Window Open */
            window_open: {
                [key: string]: [
                    boolean,
                    boolean
                ];
            };
            /** Elapsed S */
            elapsed_s: number;
            /**
             * Bands Kept
             * @default []
             */
            bands_kept?: number[];
            /**
             * Bands
             * @default 2
             */
            bands?: number;
            /**
             * Bands Searched
             * @default []
             */
            bands_searched?: number[];
            /**
             * Settled
             * @default true
             */
            settled?: boolean;
            /**
             * Search
             * @default grid
             * @enum {string}
             */
            search?: "grid" | "net";
            /**
             * Proposals
             * @default 0
             */
            proposals?: number;
            open_reason?: components["schemas"]["NestedOpenReason"] | null;
        };
        /**
         * NestedOpenReason
         * @description Why a nested fit left band places not determined: Δ and m2/m1 of explicit DPB from the
         *     neural net, for every reason; TPB and Kane + parabolic give `bounds_hold_band` only.
         *
         *     `band_2_not_needed`: one band alone fits S (+ R_H) as well as the best layout of band 2.
         *     `range_not_checked`: only in results of earlier versions, which did not check the range of every
         *     choice. The next three name the first `parameter` whose range has an open end; `window_open`
         *     says which ends are open. `range_to_search_edge`: the χ² stays inside its window up to the
         *     edge of the search range; `range_past_steps`: the check used up its refits or its time, with the
         *     χ² inside its window over `checked` (in core units); `profile_fit_failed`: a refit on the way
         *     had no result. `range_wide`: every end closes, but that of `parameter` lies further from the
         *     answer than 0.05 eV or a factor of 1.4. `range_check_cut_short`: the check used up its refits or
         *     its time before it had looked at every side, or past the ends it found.
         *     `lower_fit_found`: a refit has a lower χ² than the choice, by more than the window or at a
         *     layout further away than a determined one may lie; `equal_fit_elsewhere`: a fit
         *     inside the χ² window lies outside the closed ranges. `layout` is that fit's band offset (K) and
         *     mass ratio.
         *     `bounds_hold_band`: the data do not need `bands` (from 1), but the bounds keep them close enough
         *     to change the curves.
         */
        NestedOpenReason: {
            /**
             * Reason
             * @enum {string}
             */
            reason: "bounds_hold_band" | "band_2_not_needed" | "range_not_checked" | "range_to_search_edge" | "range_past_steps" | "range_wide" | "range_check_cut_short" | "profile_fit_failed" | "lower_fit_found" | "equal_fit_elsewhere";
            /** Parameter */
            parameter?: string | null;
            /** Checked */
            checked?: [
                number,
                number
            ] | null;
            /** Bands */
            bands?: number[] | null;
            /** Layout */
            layout?: {
                [key: string]: number;
            };
        };
        /**
         * NetRange
         * @description The temperature span a net needs, and the range of its input.
         */
        NetRange: {
            /** Min Temperature K */
            min_temperature_k: number;
            /** Max Temperature K */
            max_temperature_k: number;
        };
        /**
         * NumericalGuessFound
         * @description Seebeck-only estimate; mass magnitude remains a reference value.
         */
        NumericalGuessFound: {
            /**
             * Sign Only Parameters
             * @default [
             *       "band_mass"
             *     ]
             */
            sign_only_parameters?: string[];
            /** Rmse V Per K */
            rmse_v_per_k: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            status: "numerical_guess";
            /** Start Values */
            start_values: {
                [key: string]: number;
            };
            /** Warnings */
            warnings: ("unsorted_temperature" | "underdetermined_fit" | "m_eff_rounds_to_zero" | "estimate_at_bound" | "large_estimate_residual")[];
        };
        /**
         * ParameterIdentifiability
         * @description `standard_error` is in the parameter's core unit; `relative_error` is that over its scale.
         *
         *     The scale is |value|, or for an energy with an arbitrary origin at least the highest measured
         *     temperature in K; see `seeband_core.identifiability`.
         *
         *     Both are local Gauss–Newton estimates under the stated noise model, conditional on the
         *     parameters left out, None where not assessed. They are not confidence intervals (#182).
         */
        ParameterIdentifiability: {
            /**
             * Identification
             * @enum {string}
             */
            identification: "identified" | "weakly_identified" | "not_determined" | "not_assessed";
            /**
             * Reasons
             * @default []
             */
            reasons?: ("rank_deficient" | "error_above_100_percent" | "error_above_10_percent" | "error_above_half_bound_width" | "correlation_above_0_99" | "no_derivative" | "band_unseen" | "band_probe_failed" | "partner_at_bound" | "partner_loose_at_bound" | "doping_sign_undetermined" | "doping_level_undetermined" | "depends_on_undetermined")[];
            /** Standard Error */
            standard_error?: number | null;
            /** Relative Error */
            relative_error?: number | null;
        };
        /**
         * ParameterResponse
         * @description One parameter of a fit mode.
         *
         *     `display_range` is the control's range as a user sees it, and `core_range` is the same range in
         *     the core units of requests and results. Use these two, and do not calculate core values from the
         *     scales: `display_scale` and `fit_scale`, from control units in `value_range`, are there for
         *     information, as the desktop divides where a multiplication would change the last bit.
         *
         *     In each range, `step` is the desktop's keyboard increment, not a grid: values between steps are
         *     valid, and the default or maximum need not lie on a step.
         *
         *     `scattering` lists the types the parameter applies to, and empty means all of them. A mode with
         *     no choice of scattering uses all its parameters, whatever they list. A `fixed` parameter is set
         *     by the user, and a fit does not change it. Requests hold every parameter of a mode, including
         *     those of other scattering types. C and D are required only for mixed transport.
         *
         *     `unit` is the unit of the scaled value, and can be `dimensionless` or `unknown`. `display_unit`
         *     is the one a user sees, and `display_factor` goes from the one to the other: an energy in K is
         *     shown in eV. `display_range` is already in `display_unit`. `fit_bounds` is in core units, and is
         *     left out for a parameter that a fit does not change. `meaning` is English text, for a client
         *     with no translation.
         *
         *     `exploration_bounds` is the wide exploration preset in core units (#261): numerical allowances a
         *     user may choose as bounds, which say nothing of a sample, whether a parabolic band suits it, or
         *     its valley counts. With `exploration_by_branch`, it bounds the magnitude of a signed mass on the
         *     branch of its start value's sign, as a fit keeps that branch: [lower, upper] for a positive
         *     start and [-upper, -lower] for a negative one. For a `fixed` parameter, it is the range a typed
         *     value may take beyond `display_range`, of either sign with `exploration_by_branch`. Left out
         *     where there is no preset.
         *
         *     `held_by_default` asks a client to start this fitted parameter held at its value, which the
         *     researcher may free: SKB's Kane gap, a known input of the material more often than a quantity
         *     transport determines.
         */
        ParameterResponse: {
            /** Name */
            name: string;
            /** Meaning */
            meaning: string;
            /** Unit */
            unit: string;
            /**
             * Role
             * @enum {string}
             */
            role: "fitted" | "fixed";
            /** Scattering */
            scattering: string[];
            value_range: components["schemas"]["ValueRangeResponse"];
            display_range: components["schemas"]["ValueRangeResponse"];
            core_range: components["schemas"]["ValueRangeResponse"];
            /** Display Scale */
            display_scale: number;
            /** Fit Scale */
            fit_scale: number;
            /** Display Unit */
            display_unit: string;
            /** Display Factor */
            display_factor: number;
            fit_bounds?: components["schemas"]["BoundsResponse"] | null;
            /** Bounds Editable */
            bounds_editable: boolean;
            exploration_bounds?: components["schemas"]["BoundsResponse"] | null;
            /**
             * Exploration By Branch
             * @default false
             */
            exploration_by_branch?: boolean;
            /**
             * Held By Default
             * @default false
             */
            held_by_default?: boolean;
        };
        /**
         * ParseRequest
         * @description A text to read, as the client read it from a file or table.
         *
         *     `expected` names the quantity of a file meant to hold one, and `conductivity` reads its values
         *     as sigma, which comes back as the resistivity 1/sigma. `mapping` replaces the suggested columns
         *     with a user's choice, and the text is sent again each time, as the API keeps nothing.
         *     `interpolate` asks for each quantity on a grid within this range and its measured range.
         */
        ParseRequest: {
            /** Text */
            text: string;
            /** Expected */
            expected?: ("seebeck" | "resistivity" | "conductivity" | "hall") | null;
            /** Mapping */
            mapping?: components["schemas"]["ColumnRole"][] | null;
            interpolate?: components["schemas"]["InterpolationRange"] | null;
        };
        /**
         * ParseResponse
         * @description What the text holds. A file with problems is still a 200, with a preview and its `errors`.
         *
         *     `measurements` is empty with any `errors`. `headers` is left out when no header matches the
         *     columns. `column_count` is 0 when neither a row nor a header sets it. `preview` holds the first
         *     rows that could be read, in the order of the text and as read, and `row_count` all of them.
         *     `preview_text` holds the same values exactly as the text writes them, such as `2E+2`, for a
         *     user to compare with the file. `preview_si` holds the same rows in SI, with `null` for a
         *     column with no role or no unit: with `errors`, only a unit the request chose is kept.
         *     `mapping` is the suggestion or the user's choice, and with no readable rows, always the
         *     suggestion. `warnings`
         *     holds every kind, with at most 100 `preamble_skipped`, and `warnings_omitted` counts the rest.
         *     `interpolation_failed` names quantities that could not be interpolated, and
         *     `interpolation_failure_reasons` says why for each: `no_overlap` (the fit range and the measured
         *     range do not overlap), `overlap_too_short` (under 20 K, or under 40 K where the data narrow the
         *     range, which would give one grid point) or `fit_failed` (the polynomial could not be fitted).
         */
        ParseResponse: {
            /** Headers */
            headers?: string[] | null;
            /** Column Count */
            column_count: number;
            /** Row Count */
            row_count: number;
            /** Preview */
            preview: number[][];
            /** Preview Text */
            preview_text: string[][];
            /** Preview Si */
            preview_si: (number | null)[][];
            /** Mapping */
            mapping: components["schemas"]["ColumnRead"][];
            /** Measurements */
            measurements: {
                [key: string]: components["schemas"]["MeasurementResponse"];
            };
            /** Errors */
            errors: components["schemas"]["IssueResponse"][];
            /** Warnings */
            warnings: components["schemas"]["IssueResponse"][];
            /** Warnings Omitted */
            warnings_omitted: number;
            /** Interpolated */
            interpolated: {
                [key: string]: components["schemas"]["InterpolatedResponse"];
            };
            /** Interpolation Failed */
            interpolation_failed: ("seebeck" | "resistivity" | "hall")[];
            /** Interpolation Failure Reasons */
            interpolation_failure_reasons: {
                [key: string]: "no_overlap" | "overlap_too_short" | "fit_failed";
            };
        };
        /**
         * Prediction
         * @description The net's prediction as it is, in core units, before any rounding or limits.
         */
        Prediction: {
            /** M Eff */
            m_eff: number;
            /** Band Gap K */
            band_gap_k: number;
            /** Fermi Energy K */
            fermi_energy_k: number;
        };
        /**
         * ProfileRange
         * @description The values of one parameter that the data allow, from its χ² profile: the parameter held at
         *     each value of `points` and every other free parameter refitted there, χ² under the error model
         *     of the best solution. `lower` and `upper` are the furthest values on each side of the best
         *     whose χ² stays within `threshold` (the report's `delta_chi2`) of the best. Each side's limit
         *     says why it ends: `chi2` where χ² rises past the threshold; `bound` at the parameter's bound,
         *     or at 0 for two bands of one type with equal valleys, whose other side is the same fit
         *     relabelled, with χ² still within it, so the data allow more than the bound lets the fit reach;
         *     `domain` where the model has no result further out and `budget` where the time for the profile
         *     ran out, so the scan stopped there and says nothing of what lies beyond.
         *     `points` holds each value held and its χ², in core units, in increasing value. Each side
         *     steps out from the furthest of the best and the alternatives within the threshold, refitting
         *     from the previous point, so it can miss a lower minimum elsewhere: its range is the least the
         *     data allow, not the most. Between the best and such an alternative it is not scanned, so the
         *     range can include values there that are not within the threshold, as a span between minima
         *     does. `lower_chi2` is the lowest χ²
         *     the profile met, which is below the best's only where the search missed that point.
         */
        ProfileRange: {
            /** Lower */
            lower: number;
            /** Upper */
            upper: number;
            /**
             * Lower Limit
             * @enum {string}
             */
            lower_limit: "chi2" | "bound" | "domain" | "budget";
            /**
             * Upper Limit
             * @enum {string}
             */
            upper_limit: "chi2" | "bound" | "domain" | "budget";
            /** Threshold */
            threshold: number;
            /** Points */
            points: [
                number,
                number
            ][];
            /** Lower Chi2 */
            lower_chi2: number;
        };
        /**
         * QuantityAdequacy
         * @description How one quantity's residuals compare with its stated errors at the result.
         *
         *     `chi2` is Σ((model − data)/σ)² over its `points`. `runs` counts runs of one residual sign in
         *     temperature order, `expected_runs` the mean for independent signs, and `runs_z` the normal
         *     score of the difference; a large negative score means the residuals follow a trend the model
         *     misses. None where the test is not defined.
         */
        QuantityAdequacy: {
            /** Chi2 */
            chi2: number;
            /** Points */
            points: number;
            /** Runs */
            runs: number;
            /** Expected Runs */
            expected_runs: number;
            /** Runs Z */
            runs_z: number | null;
        };
        /**
         * ReadyResponse
         * @example {
         *       "status": "ready"
         *     }
         */
        ReadyResponse: {
            /**
             * Status
             * @constant
             */
            status: "ready";
        };
        /** ResidualDiagnostics */
        ResidualDiagnostics: {
            /** Rmse */
            rmse: number;
            /** Relative L2 */
            relative_l2: number | null;
            /** Unit */
            unit: string;
        };
        /**
         * RmseResponse
         * @description `value` is null where the result is not finite, as when the model has no finite value.
         */
        RmseResponse: {
            /** Value */
            value: number | null;
            /** Unit */
            unit: string;
        };
        /**
         * SamplePoint
         * @description The measurements at the sweep's temperature, in SI, with n_H = 1/(e|R_H|) in cm⁻³. Null
         *     where a quantity was not sent or that temperature is outside its measured range. n_H takes
         *     |R_H| whatever its sign, as a point to compare with, while the model's n_H is for its own
         *     carrier type only.
         */
        SamplePoint: {
            /** Seebeck V Per K */
            seebeck_v_per_k: number | null;
            /** Electrical Conductivity S Per M */
            electrical_conductivity_s_per_m: number | null;
            /** Hall Concentration Per Cm3 */
            hall_concentration_per_cm3: number | null;
        };
        /**
         * StartRequest
         * @description The body of `POST /api/fit`, and `hall_check`: R_H in m³/C where the fit mode does not fit
         *     it, for the sign check only. Its points in the fit range count; it holds at most as many points
         *     as a measurement.
         * @example {
         *       "band_1_degeneracy": 1,
         *       "band_2_degeneracy": 1,
         *       "band_configuration": "vb_cb",
         *       "bounds": {
         *         "band_offset_k": {
         *           "lower": 0,
         *           "upper": 4000
         *         },
         *         "mass_ratio": {
         *           "lower": 0.1,
         *           "upper": 10
         *         },
         *         "mu_300_k": {
         *           "lower": -23209,
         *           "upper": 23209
         *         }
         *       },
         *       "fit_mode": "dpb_s",
         *       "max_temperature_k": 500,
         *       "measurements": {
         *         "seebeck": {
         *           "temperature_k": [
         *             100,
         *             200,
         *             300,
         *             400,
         *             500
         *           ],
         *           "values": [
         *             0.0002,
         *             0.00023,
         *             0.000089,
         *             0.000038,
         *             0.000021
         *           ]
         *         }
         *       },
         *       "min_temperature_k": 100,
         *       "model": "dpb",
         *       "parameterization": "explicit_potential_v1",
         *       "start": {
         *         "band_offset_k": 1000,
         *         "m1": 1,
         *         "mass_ratio": 1.01,
         *         "mu_300_k": 372.6
         *       }
         *     }
         */
        StartRequest: {
            /** Model */
            model: string;
            /**
             * Parameterization
             * @default legacy_fermi
             * @enum {string}
             */
            parameterization?: "legacy_fermi" | "explicit_density_v1" | "explicit_fermi_v1" | "explicit_potential_v1" | "band_composition_v1";
            /** Band Configuration */
            band_configuration?: ("vb_vb" | "vb_cb" | "cb_cb") | null;
            /** Net Electron Density Per M3 */
            net_electron_density_per_m3?: number | null;
            /** Carrier Type */
            carrier_type?: ("p" | "n") | null;
            /**
             * Band Offset Slope Ev Per K
             * @default 0
             */
            band_offset_slope_ev_per_k?: number;
            /** Bands */
            bands?: components["schemas"]["BandInput"][] | null;
            /** Fit Mode */
            fit_mode: string;
            /** Scattering */
            scattering?: string | null;
            /** Start */
            start: {
                [key: string]: number;
            };
            /** Bounds */
            bounds?: {
                [key: string]: components["schemas"]["BoundsInput"];
            };
            /** Min Temperature K */
            min_temperature_k: number;
            /** Max Temperature K */
            max_temperature_k: number;
            /** Band 1 Degeneracy */
            band_1_degeneracy?: number | null;
            /** Band 2 Degeneracy */
            band_2_degeneracy?: number | null;
            /**
             * Extrapolated
             * @default false
             */
            extrapolated?: boolean;
            /** Held */
            held?: string[];
            /** Measurements */
            measurements: {
                [key: string]: components["schemas"]["MeasurementInput"];
            };
            /**
             * Algorithm
             * @default fit-engine-v1
             * @enum {string}
             */
            algorithm?: "verified-sequential-v2" | "joint-least-squares-v1" | "fit-engine-v1";
            /** Error Scales */
            error_scales?: {
                [key: string]: number;
            } | null;
            /** Relative Errors */
            relative_errors?: {
                [key: string]: number;
            } | null;
            /** Budget S */
            budget_s?: number | null;
            /** Starts */
            starts?: number | null;
            /** Seed */
            seed?: number | null;
            /** Measured Points */
            measured_points?: {
                [key: string]: number;
            } | null;
            /**
             * Band Parameters From
             * @default joint
             * @enum {string}
             */
            band_parameters_from?: "joint" | "seebeck" | "nested";
            hall_check?: components["schemas"]["MeasurementInput"] | null;
        };
        /**
         * StartResponse
         * @description Start values in core units, by the parameter names of the fit mode, every parameter of the
         *     start included. `source` says which candidate has the lowest χ² on the points in the fit range,
         *     with the engine's default errors: `given` the start sent, `carrier_type` that start with its
         *     bands set for the carrier type, `net` the neural net's best layout (explicit DPB: lowest χ² on
         *     S and R_H, ρ setting only the scale A or F), `prefit` a short fit on a few points of each
         *     quantity (the other models).
         *     `carrier_type` is the one used, None where neither S nor the request gives one, and
         *     `carrier_type_from_s` says whether S gave it. `chi2` and `chi2_given` are the χ² of the answer
         *     and of the start sent, None where it has no curve. `hall_sign_conflict` says that R_H (of the
         *     mode, or `hall_check`) has the other sign than the carrier type S gives, in its coolest lobe,
         *     where the bands are all of one type: they cannot fit that, and often the file holds |R_H| or
         *     another sign convention. Bands of both types can give S and R_H opposite signs, so it is
         *     never set for them, nor for a carrier type the user chose. The data stay as sent.
         * @example {
         *       "carrier_type": "p",
         *       "carrier_type_from_s": true,
         *       "chi2": 3.2,
         *       "chi2_given": 2900,
         *       "hall_sign_conflict": false,
         *       "source": "prefit",
         *       "values": {
         *         "band_mass": -1.01,
         *         "mu_300_k": -196
         *       }
         *     }
         */
        StartResponse: {
            /** Values */
            values: {
                [key: string]: number;
            };
            /**
             * Source
             * @enum {string}
             */
            source: "net" | "prefit" | "carrier_type" | "given";
            /** Carrier Type */
            carrier_type: ("p" | "n") | null;
            /** Carrier Type From S */
            carrier_type_from_s: boolean;
            /** Chi2 */
            chi2: number | null;
            /** Chi2 Given */
            chi2_given: number | null;
            /** Hall Sign Conflict */
            hall_sign_conflict: boolean;
        };
        /**
         * StatedErrorChi2
         * @description χ² of a verified fit's returned curves under the documented default errors.
         *
         *     The verified method minimises its own stage objectives, not this χ²; it is reported so that its
         *     results can be judged on the same scale as `fit-engine-v1`'s. `errors` holds ε of each quantity
         *     and `error_floors` the absolute floor a in SI units, with σ² = (ε·y)² + a² (`fit_engine.
         *     error_model`). σ is taken from the measured value y, not from the curve as the engine does
         *     after its fit: a curve far from the data would otherwise widen its own errors, capping each
         *     point near (1/ε)². The errors are treated as independent on every point. A ρ or R_H measured
         *     as 0 at every point has no error scale and is left out of every other field; `left_out` names
         *     it. `points_counted` holds each quantity's points as counted: with interpolated data and
         *     `FitRequest.measured_points`, min(n, m) of n interpolated points from m measured ones, each
         *     residual weighing m/n in χ² as in the engine. `dof` is the number of points counted less the
         *     number of fitted parameters, including any at a bound; `reduced_chi2` is None without degrees
         *     of freedom.
         */
        StatedErrorChi2: {
            /** Errors */
            errors: {
                [key: string]: number;
            };
            /** Error Floors */
            error_floors: {
                [key: string]: number;
            };
            /** Chi2 */
            chi2: number;
            /** Dof */
            dof: number;
            /** Reduced Chi2 */
            reduced_chi2: number | null;
            /** Chi2 By Quantity */
            chi2_by_quantity: {
                [key: string]: number;
            };
            /**
             * Left Out
             * @default []
             */
            left_out?: ("seebeck" | "resistivity" | "hall")[];
            /** Points Counted */
            points_counted?: {
                [key: string]: number;
            };
        };
        /**
         * TemperatureRange
         * @description What the points of one temperature range contribute at a fit result.
         *
         *     `lower_k` and `upper_k` bound the range, both included at the ends of the data, lower included
         *     otherwise. `points` counts every quantity's points in it. `information_share` is its share of
         *     the fit's information, the sum of its points' leverages over the number of parameters assessed.
         *     `error_growth` is, for each assessed parameter, its standard error with the range's points left
         *     out over its standard error with them, under the same noise levels; None where leaving them out
         *     leaves the parameters undetermined. Like the standard errors, these are local and conditional.
         */
        TemperatureRange: {
            /** Lower K */
            lower_k: number;
            /** Upper K */
            upper_k: number;
            /** Points */
            points: number;
            /** Information Share */
            information_share: number;
            /** Error Growth */
            error_growth: {
                [key: string]: number | null;
            };
        };
        /** ValueRangeResponse */
        ValueRangeResponse: {
            /** Minimum */
            minimum: number;
            /** Maximum */
            maximum: number;
            /** Step */
            step: number;
            /** Default */
            default: number;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    get_health: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HealthResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_ready: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReadyResponse"];
                };
            };
            /** @description The calculation workers are not ready yet. */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_models: {
        parameters: {
            query?: {
                parameterization?: "legacy_fermi" | "explicit_density_v1" | "explicit_fermi_v1" | "explicit_potential_v1" | "band_composition_v1";
                /** @description The parameter that fills the bands of every model but DPB, whose `parameterization` says it: `fermi_energy`, or `mu_300_k` for `chemical_potential`. */
                filling?: "fermi_energy" | "chemical_potential";
            };
            header?: {
                "if-none-match"?: string | null;
            };
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    /** @example no-cache */
                    "Cache-Control"?: string;
                    /** @example "0a0bbaeb163df528744922f6efffae5d" */
                    ETag?: string;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelsResponse"];
                };
            };
            /** @description The descriptions have not changed since the given `If-None-Match` */
            304: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    migrate_dpb: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["LegacyDpbPoint"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConvertedDpbPoint"];
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    convert_level: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FermiEnergyPoint"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConvertedFermiEnergy"];
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_calc: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CalcRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CalcResponse"];
                };
            };
            /** @description Invalid request or calculation has no result */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description The server is busy; try again after Retry-After */
            503: {
                headers: {
                    /** @example 2 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_calc_batch: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CalcBatchRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CalcBatchResponse"];
                };
            };
            /** @description Invalid request as a whole, such as an unknown parameter or a repeated kind. A kind that is refused, fails, crashes or runs out of time answers in its own item, and the batch with 200 even when every item is an error, so a client reads each item's status. */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description The server is busy; try again after Retry-After */
            503: {
                headers: {
                    /** @example 2 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_doping_sweep: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DopingSweepRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DopingSweepResponse"];
                };
            };
            /** @description Invalid request or no result */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description The server is busy; try again after Retry-After */
            503: {
                headers: {
                    /** @example 2 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_band_diagram: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["BandDiagramRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BandDiagramResponse"];
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_parse: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ParseRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ParseResponse"];
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description The server is busy; try again after Retry-After */
            503: {
                headers: {
                    /** @example 2 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_guess: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GuessRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["GuessFound"] | components["schemas"]["NumericalGuessFound"] | components["schemas"]["GuessUnsupported"] | components["schemas"]["GuessNoNet"] | components["schemas"]["GuessNotFinite"];
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description The server is busy; try again after Retry-After */
            503: {
                headers: {
                    /** @example 2 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_start: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StartRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StartResponse"];
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_fit: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FitApiRequest"];
            };
        };
        responses: {
            /** @description Events of the fit. The last is `done` or `error` */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "text/event-stream": unknown;
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_demo: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DemoResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_feedback: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FeedbackRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["FeedbackResponse"];
                };
            };
            /** @description Too many requests from this client, or for the server */
            429: {
                headers: {
                    /** @example 5 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description GitHub did not take the report */
            502: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description The server is busy; try again after Retry-After */
            503: {
                headers: {
                    /** @example 2 */
                    "Retry-After"?: number;
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Default Response */
            default: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
}
